"""Navigate Chrome through its native address control and verify the document URL."""

import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

import httpx


def destination(text):
    """Accept web destinations and explicit local HTML files, never search or run commands."""
    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text) > 8192
        or re.search(r"[\x00-\x1f\x7f]", text)
    ):
        raise ValueError("Give one complete address.")
    text = text.strip()
    if text.lower().startswith("file:") or re.match(r"^[a-zA-Z]:[\\/]", text):
        if text.lower().startswith("file:"):
            parts = urlsplit(text)
            if parts.netloc or parts.query or parts.fragment:
                raise ValueError("Use a local HTML file path.")
            text = unquote(parts.path.removeprefix("/"))
        if not re.match(r"^[a-zA-Z]:[\\/]", text) or ":" in text[2:]:
            raise ValueError("Use a local drive path.")
        path = Path(text)
        if path.suffix.lower() not in (".html", ".htm") or not path.is_file():
            raise ValueError("Select an existing local HTML file.")
        return path.as_uri()
    if not re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", text):
        local = re.match(
            r"^(localhost|127[.]0[.]0[.]1|\[::1\])(:|/|$)", text, re.IGNORECASE
        )
        text = ("http://" if local else "https://") + text
    parts = urlsplit(text)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or "@" in parts.netloc
        or "\\" in text
        or "%" in parts.netloc
        or any(c.isspace() for c in parts.netloc)
    ):
        raise ValueError("Use HTTP or HTTPS without credentials.")
    try:
        url = httpx.URL(text)
    except httpx.InvalidURL as exc:
        raise ValueError("Invalid web address.") from exc
    host = url.raw_host.decode("ascii")
    if ":" not in host and not re.fullmatch(
        r"(?:[a-z0-9-]+\.)+[a-z0-9-]+\.?|localhost", host
    ):
        raise ValueError("Give a complete domain name or localhost.")
    return str(url.copy_with(path="/") if not parts.path else url)


def same_address(expected, actual):
    if expected.startswith("file:"):
        return actual.startswith("file:") and unquote(actual) == unquote(expected)
    try:
        return httpx.URL(actual) == httpx.URL(expected)
    except (ValueError, httpx.InvalidURL):
        return False


def focused_control(hwnd):
    from pywinauto.controls.uiawrapper import UIAWrapper
    from pywinauto.uia_defines import IUIA
    from pywinauto.uia_element_info import UIAElementInfo

    from steer_windows import foreground
    from windows_media import target, unlocked

    unlocked()
    foreground(hwnd)
    pid, app = target(hwnd)
    if app.lower() != "chrome.exe":
        raise RuntimeError("Chrome lost focus.")
    element = IUIA().iuia.GetFocusedElement()
    if not element or element.CurrentProcessId != pid or element.CurrentIsPassword:
        raise RuntimeError("Chrome focus unavailable.")
    control = UIAWrapper(UIAElementInfo(element))
    if control.top_level_parent().handle != hwnd:
        raise RuntimeError("Chrome window changed.")
    return control


def address_field(hwnd, automation_id=None):
    edit = focused_control(hwnd)
    info = edit.element_info
    if (
        info.control_type == "Edit"
        and info.class_name == "OmniboxViewViews"
        and (automation_id is None or info.automation_id == automation_id)
        and edit.parent().element_info.class_name == "LocationBarView"
        and info.element.CurrentHasKeyboardFocus
        and not edit.iface_value.CurrentIsReadOnly
    ):
        return edit
    return None


def set_address(hwnd, text, automation_id=None):
    from steer_windows import foreground

    edit = address_field(hwnd, automation_id)
    if edit is None:
        raise RuntimeError("Focus the Chrome address bar first.")
    foreground(hwnd)
    edit.iface_value.SetValue(text)
    current = address_field(hwnd, automation_id)
    if current is None or current.iface_value.CurrentValue != text:
        raise RuntimeError("Chrome address did not match. Enter was not pressed.")


def document_address(hwnd):
    current = focused_control(hwnd)
    for _ in range(20):
        if current.handle == hwnd:
            break
        parent = current.parent()
        if not parent:
            break
        info = current.element_info
        if (
            info.control_type == "Document"
            and info.automation_id == "RootWebArea"
            and parent.element_info.class_name == "Chrome_WidgetWin_1"
        ):
            return current.iface_value.CurrentValue
        current = parent
    return ""


def choose_window(hwnd):
    import win32gui
    from pywinauto import Desktop

    from windows_media import target, windows

    if hwnd is None:
        handles = [
            w["hwnd"]
            for w in windows()
            if w["app"].lower() == "chrome.exe"
            and win32gui.GetClassName(w["hwnd"]) == "Chrome_WidgetWin_1"
        ]
        if not handles:
            exe = next(
                (
                    Path(os.environ[k]) / "Google/Chrome/Application/chrome.exe"
                    for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
                    if k in os.environ
                    and (
                        Path(os.environ[k]) / "Google/Chrome/Application/chrome.exe"
                    ).is_file()
                ),
                None,
            )
            if exe is None:
                raise RuntimeError("Open Google Chrome first.")
            os.startfile(str(exe), arguments="--new-window about:blank")
            for _ in range(50):
                time.sleep(0.1)
                handles = [
                    w["hwnd"] for w in windows() if w["app"].lower() == "chrome.exe"
                ]
                if handles:
                    break
        if not handles:
            raise RuntimeError("Chrome did not open.")
        hwnd = handles[0]
    if (
        target(hwnd)[1].lower() != "chrome.exe"
        or win32gui.GetClassName(hwnd) != "Chrome_WidgetWin_1"
    ):
        raise ValueError("Share Chrome or the display to navigate.")
    if win32gui.GetForegroundWindow() != hwnd:
        Desktop(backend="win32").window(handle=hwnd).set_focus()
    return hwnd


def navigate(url, hwnd=None):
    import win32api

    from steer_windows import hotkey

    expected = destination(url)
    try:
        from comtypes import COMError
        from pywinauto.uia_defines import NoPatternInterfaceError

        hwnd = choose_window(hwnd)
        if any(win32api.GetAsyncKeyState(k) & 0x8000 for k in (16, 17, 18, 91, 92)):
            raise RuntimeError("Release keyboard modifiers first.")
        hotkey("ctrl+t", hwnd)
        for _ in range(40):
            time.sleep(0.075)
            edit = address_field(hwnd)
            if edit is not None and not edit.iface_value.CurrentValue:
                break
        else:
            raise RuntimeError("New Chrome tab did not focus an empty address bar.")
        set_address(hwnd, expected, edit.element_info.automation_id)
        if any(win32api.GetAsyncKeyState(k) & 0x8000 for k in (16, 17, 18, 91, 92)):
            raise RuntimeError("A modifier was pressed. Enter was not sent.")
        hotkey("enter", hwnd)
        for _ in range(48):
            time.sleep(0.15)
            try:
                if same_address(expected, document_address(hwnd)):
                    return {"submitted": True, "address_verified": True}
            except (COMError, NoPatternInterfaceError):
                continue
        return {"submitted": True, "address_verified": False}
    except (COMError, NoPatternInterfaceError) as exc:
        raise RuntimeError(
            "Chrome control unavailable. Navigation unconfirmed."
        ) from exc


async def open_chrome_url(url, hwnd=None):
    # UI Automation objects belong to their COM apartment. Keep them off the
    # media event loop and out of the shared worker pool, even on cancellation.
    address = destination(url)
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-X",
        "utf8",
        str(Path(__file__).resolve()),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env={k: v for k, v in os.environ.items() if not k.endswith("API_KEY")},
    )
    try:
        async with asyncio.timeout(18):
            out, _ = await proc.communicate(
                json.dumps({"url": address, "hwnd": hwnd}).encode()
            )
        if proc.returncode:
            raise RuntimeError("Chrome automation failed. Navigation unconfirmed.")
        return json.loads(out)
    except TimeoutError as exc:
        raise RuntimeError("Chrome timed out. Navigation unconfirmed.") from exc
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()


if __name__ == "__main__":
    try:
        print(json.dumps(navigate(**json.load(sys.stdin))))
    except (OSError, RuntimeError, ValueError) as exc:
        print(json.dumps({"error": str(exc), "address_verified": False}))
