"""One-shot desktop controls for Pi. Coordinates are physical desktop pixels."""

import argparse
import asyncio
import json
import sys
import time
import uuid
from pathlib import Path

import win32api
import win32clipboard
import win32con
import win32gui
from PIL import Image

from windows_media import bounds, picture, target, unlocked, windows

STORE = Path(__file__).resolve().parent / ".data" / "snapshots"


def foreground(hwnd):
    if hwnd != win32gui.GetForegroundWindow():
        raise RuntimeError(
            "Foreground window changed. Activate and inspect the target again."
        )


def select(app):
    if not app:
        return win32gui.GetForegroundWindow()
    matches = [
        w["hwnd"]
        for w in windows()
        if app.lower()
        in (str(w["hwnd"]), w["app"].lower(), Path(w["app"]).stem.lower())
    ]
    if len(matches) != 1:
        raise ValueError("Select one visible window by numeric HWND from apps.")
    return matches[0]


def ui(hwnd):
    from pywinauto import Desktop

    return Desktop(backend="uia").window(handle=hwnd).wrapper_object()


def describe(control, key):
    info = control.element_info
    r = control.rectangle()
    password = bool(info.element.CurrentIsPassword)
    return dict(
        id=key,
        role=info.control_type,
        automationId=info.automation_id,
        className=info.class_name,
        label="" if password else info.name,
        password=password,
        focused=bool(info.element.CurrentHasKeyboardFocus),
        rect=[r.left, r.top, r.right, r.bottom],
    )


def controls(hwnd):
    return [
        describe(c, f"E{i}")
        for i, c in enumerate(ui(hwnd).descendants()[:500])
        if c.is_visible()
    ]


async def recognize(image, origin=(0, 0)):
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise RuntimeError("Install Windows OCR for a preferred language.")
    writer = DataWriter()
    writer.write_bytes(image.convert("RGBA").tobytes("raw", "BGRA"))
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(), BitmapPixelFormat.BGRA8, image.width, image.height
    )
    result = await engine.recognize_async(bitmap)
    words = []
    for line in result.lines:
        for word in line.words:
            r = word.bounding_rect
            x, y = int(r.x) + origin[0], int(r.y) + origin[1]
            words.append(
                dict(
                    id=f"O{len(words)}",
                    label=word.text,
                    role="OCR",
                    rect=[x, y, x + int(r.width), y + int(r.height)],
                )
            )
    return words


def geometry(hwnd):
    pid, app = target(hwnd)
    return dict(hwnd=hwnd, pid=pid, app=app, rect=list(bounds(hwnd)))


def snapshot(hwnd, ax_only=False, ocr=False):
    meta = geometry(hwnd)
    meta["elements"] = controls(hwnd)
    key = uuid.uuid4().hex
    STORE.mkdir(parents=True, exist_ok=True)
    if not ax_only:
        image = picture(hwnd, (meta["pid"], meta["app"]))
        path = STORE / f"{key}.png"
        image.save(path)
        meta.update(screenshot=str(path), width=image.width, height=image.height)
        if ocr:
            meta["elements"].extend(asyncio.run(recognize(image, meta["rect"][:2])))
    if geometry(hwnd)["rect"] != meta["rect"]:
        raise RuntimeError("Window moved. Capture again.")
    meta.update(snapshot=key, created=time.time())
    (STORE / f"{key}.json").write_text(json.dumps(meta), encoding="utf-8")
    return meta


def restore(key):
    if not key or uuid.UUID(hex=key).hex != key:
        raise ValueError("Pass a recent --snapshot ID.")
    data = json.loads((STORE / f"{key}.json").read_text(encoding="utf-8"))
    if time.time() - data["created"] > 120 or any(
        data[k] != v for k, v in geometry(data["hwnd"]).items()
    ):
        raise ValueError("Snapshot expired or window changed. Capture again.")
    return data


def find(elements, query):
    exact = [e for e in elements if e["id"] == query]
    return exact or [e for e in elements if query.casefold() in e["label"].casefold()]


def point(data, x, y, on=None):
    left, top, right, bottom = data["rect"]
    if on:
        matches = find(data["elements"], on)
        if len(matches) != 1:
            raise ValueError("Target missing or ambiguous.")
        e = matches[0]
        if e["role"] != "OCR":
            current = find(controls(data["hwnd"]), e["id"])
            if not current or any(
                current[0][k] != e[k] for k in ("label", "rect", "role")
            ):
                raise ValueError("Control changed. Capture again.")
        a, b, c, d = e["rect"]
        pos = (a + c) // 2, (b + d) // 2
    else:
        if x is None or y is None or "width" not in data:
            raise ValueError("Use --x and --y in the screenshot or --on ID.")
        pos = (
            left + x * (right - left) // data["width"],
            top + y * (bottom - top) // data["height"],
        )
    if not (left <= pos[0] < right and top <= pos[1] < bottom):
        raise ValueError("Outside target.")
    hit = win32gui.WindowFromPoint(pos)
    if not hit or win32gui.GetAncestor(hit, win32con.GA_ROOT) != data["hwnd"]:
        raise RuntimeError("Target is covered.")
    return pos


def hotkey(chord, hwnd):
    names = {
        "ctrl": 17,
        "alt": 18,
        "shift": 16,
        "win": 91,
        "enter": 13,
        "return": 13,
        "tab": 9,
        "esc": 27,
        "space": 32,
        "backspace": 8,
        "delete": 46,
        "left": 37,
        "up": 38,
        "right": 39,
        "down": 40,
        "home": 36,
        "end": 35,
        "pageup": 33,
        "pagedown": 34,
        **{f"f{i}": 111 + i for i in range(1, 25)},
    }
    keys = [
        ord(k.upper()) if len(k) == 1 and k.isascii() and k.isalnum() else names[k]
        for k in chord.lower().split("+")
    ]
    pressed = []
    try:
        for key in keys:
            foreground(hwnd)
            # Without E0, OTClient interprets VK_LEFT etc. as numpad keys.
            scan = win32api.MapVirtualKey(key, 0)
            flags = win32con.KEYEVENTF_EXTENDEDKEY if 37 <= key <= 40 else 0
            win32api.keybd_event(key, scan, flags, 0)
            pressed.append((key, scan, flags))
        if len(keys) == 1 and 37 <= keys[0] <= 40:
            time.sleep(0.065)
    finally:
        for key, scan, flags in reversed(pressed):
            win32api.keybd_event(key, scan, flags | win32con.KEYEVENTF_KEYUP, 0)


def typing_target(data, current, into):
    focused = [e for e in current if e.get("focused")]
    # Chrome also marks the page and embedded documents as focused.
    if (
        data["app"].lower() == "chrome.exe"
        and len(focused) > 1
        and not any(e["password"] for e in focused)
    ):
        candidates = [
            e
            for e in focused
            if (e["role"], e["automationId"]) != ("Document", "RootWebArea")
        ]
        if (
            len(candidates) == 1
            and candidates[0].get("className") == "OmniboxViewViews"
            and candidates[0]["role"] == "Edit"
        ):
            focused = candidates
    if (
        len(focused) != 1
        or focused[0]["password"]
        or focused[0]["role"] not in ("Edit", "Document")
    ):
        raise ValueError("Focus a non-password edit control first.")
    field = focused[0]
    if into and field["id"] != into:
        raise ValueError("The selected edit control does not have focus.")
    old = next((e for e in data["elements"] if e["id"] == field["id"]), None)
    if (
        not old
        or old.get("password")
        or any(
            old.get(k) != field.get(k)
            for k in ("automationId", "role", "rect", "focused", "className")
        )
    ):
        raise ValueError("Focus changed. Inspect the field again.")
    return field


def dispatch(a):
    cmd = a.command
    if cmd == "ocr" and a.image:
        with Image.open(a.image) as image:
            return dict(words=asyncio.run(recognize(image)))
    unlocked()
    if cmd == "doctor":
        return dict(
            desktop="unlocked",
            capture=picture().size,
            automation=bool(ui(select(None))),
        )
    if cmd == "screens":
        return [
            win32api.GetMonitorInfo(m) for m, _, _ in win32api.EnumDisplayMonitors()
        ]
    if cmd == "apps":
        if a.value == "activate":
            if not (a.app or a.extra):
                raise ValueError("Select the application to activate.")
            hwnd = select(a.app or a.extra)
            win32gui.SetForegroundWindow(hwnd)
            foreground(hwnd)
            return geometry(hwnd)
        return list(windows())
    if cmd == "clipboard":
        win32clipboard.OpenClipboard()
        try:
            if a.value == "set" and a.extra is not None:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText(a.extra, win32con.CF_UNICODETEXT)
                return dict(ok=True)
            return dict(text=win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT))
        finally:
            win32clipboard.CloseClipboard()
    if cmd in ("see", "ocr", "focus", "wait", "window"):
        hwnd = select(a.app)
        target(hwnd)
        if cmd == "window":
            states = {"maximize": 3, "minimize": 6, "restore": 9}
            if a.value in states:
                win32gui.ShowWindow(hwnd, states[a.value])
                return dict(ok=True)
            if a.value == "move":
                win32gui.SetWindowPos(hwnd, 0, a.x, a.y, 0, 0, 5)
            return geometry(hwnd)
        if cmd == "focus":
            return dict(hwnd=hwnd, focused=[e for e in controls(hwnd) if e["focused"]])
        if cmd == "wait":
            until = time.monotonic() + a.timeout
            while True:
                matches = find(controls(hwnd), a.query or a.value)
                if matches:
                    return matches
                if time.monotonic() >= until:
                    raise TimeoutError("Control did not appear.")
                time.sleep(0.2)
        return snapshot(hwnd, a.ax_only, a.ocr or cmd == "ocr")
    data = restore(a.snapshot)
    if cmd == "find":
        return find(data["elements"], a.value)
    hwnd = data["hwnd"]
    foreground(hwnd)
    if cmd == "type":
        field = typing_target(data, controls(hwnd), a.into)
        if (
            data["app"].lower() == "chrome.exe"
            and field.get("className") == "OmniboxViewViews"
        ):
            from chrome_windows import set_address

            set_address(hwnd, a.value, field["automationId"])
            return {"ok": True, "address_entered": True}
        from pywinauto.keyboard import KeyAction

        raw = a.value.encode("utf-16-le")
        for offset in range(0, len(raw), 2):
            foreground(hwnd)
            KeyAction(chr(int.from_bytes(raw[offset : offset + 2], "little"))).run()
    elif cmd == "hotkey":
        if data["app"].lower() == "otclient.exe" and a.value in (
            "left",
            "right",
            "up",
            "down",
        ):
            from windows_actions import otclient_step

            return otclient_step(a.value, hwnd)
        hotkey(a.value, hwnd)
    else:
        from pywinauto import mouse

        start = point(data, a.x, a.y, a.on)
        foreground(hwnd)
        if cmd == "click":
            mouse.click(button=a.button, coords=start)
        elif cmd == "drag":
            end = point(data, a.to_x, a.to_y)
            mouse.press(coords=start)
            try:
                mouse.move(coords=end)
            finally:
                mouse.release(coords=end)
        elif cmd == "scroll":
            mouse.scroll(coords=start, wheel_dist=int(a.value))
    return dict(ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices="doctor screens apps see focus ocr click type hotkey scroll drag window clipboard find wait".split(),
    )
    parser.add_argument("value", nargs="?")
    parser.add_argument("extra", nargs="?")
    for flag in ("app", "snapshot", "on", "into", "image"):
        parser.add_argument("--" + flag)
    for flag in ("x", "y", "to-x", "to-y"):
        parser.add_argument("--" + flag, type=int)
    for flag in ("json", "ocr", "ax-only", "store"):
        parser.add_argument("--" + flag, action="store_true")
    parser.add_argument("--for", dest="query")
    parser.add_argument("--button", choices=("left", "right", "middle"), default="left")
    parser.add_argument("--timeout", type=float, default=10)
    try:
        print(json.dumps(dispatch(parser.parse_intermixed_args())))
    except Exception as exc:
        print(json.dumps(dict(ok=False, error=str(exc))))
        sys.exit(1)


if __name__ == "__main__":
    main()
