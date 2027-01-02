"""Native Windows capture helper, Calculator controls and offline SAPI speech."""

import ctypes
import io
import sys
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

import pywintypes
import win32api
import win32con
import win32gui
import win32process
import win32service
from PIL import Image, ImageGrab

# All rectangles and click coordinates use physical pixels, including mixed DPI.
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))


def unlocked():
    try:
        desk = win32service.OpenInputDesktop(0, False, win32con.DESKTOP_READOBJECTS)
        try:
            if (
                win32service.GetUserObjectInformation(desk, win32con.UOI_NAME).lower()
                == "default"
            ):
                return
        finally:
            desk.CloseDesktop()
    except pywintypes.error:
        pass
    raise RuntimeError("Unlock the interactive Windows desktop first.")


def owner(hwnd):
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    handle = win32api.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    try:
        return pid, Path(win32process.GetModuleFileNameEx(handle, 0)).name
    finally:
        handle.Close()


def target(hwnd):
    if (
        not hwnd
        or not win32gui.IsWindowVisible(hwnd)
        or win32gui.IsIconic(hwnd)
        or win32gui.GetAncestor(hwnd, win32con.GA_ROOT) != hwnd
    ):
        raise RuntimeError("Window is unavailable or minimized. List windows again.")
    cloaked = ctypes.c_int()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
    if cloaked.value:
        raise RuntimeError("Window is hidden.")
    return owner(hwnd)


def windows():
    unlocked()
    handles = []
    win32gui.EnumWindows(lambda h, _: handles.append(h), None)
    for hwnd in handles:
        try:
            pid, app = target(hwnd)
            x, y, r, b = win32gui.GetWindowRect(hwnd)
            if r - x > 1 and b - y > 1 and win32gui.GetWindowTextLength(hwnd):
                yield dict(
                    hwnd=hwnd, pid=pid, app=app, x=x, y=y, width=r - x, height=b - y
                )
        except (RuntimeError, pywintypes.error):
            continue


def bounds(hwnd):
    # WGC excludes the invisible resizing margin in GetWindowRect.
    rect = wintypes.RECT()
    if not ctypes.windll.dwmapi.DwmGetWindowAttribute(
        hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)
    ):
        return rect.left, rect.top, rect.right, rect.bottom
    return win32gui.GetWindowRect(hwnd)


@contextmanager
def frames(window=None, identity=None, *, interval_ms=100):
    unlocked()
    if window is None:

        def desktop():
            unlocked()
            return ImageGrab.grab(include_layered_windows=True)

        yield desktop
        return

    from windows_capture import WindowsCapture

    hwnd = int(window)
    expected = identity or target(hwnd)
    if target(hwnd) != expected:
        raise RuntimeError("Window owner changed.")
    capture = WindowsCapture(
        cursor_capture=False, window_hwnd=hwnd, minimum_update_interval=interval_ms
    )
    ready, closed = threading.Event(), threading.Event()
    latest = None

    @capture.event
    def on_frame_arrived(frame, control):
        nonlocal latest
        latest = Image.frombytes(
            "RGB",
            (frame.width, frame.height),
            frame.frame_buffer.tobytes(),
            "raw",
            "BGRX",
        )
        ready.set()

    @capture.event
    def on_closed():
        closed.set()
        ready.set()

    def grab():
        unlocked()
        if (
            not ready.wait(4)
            or closed.is_set()
            or control.is_finished()
            or latest is None
            or target(hwnd) != expected
        ):
            raise RuntimeError(
                "Window capture unavailable. Select a visible window again."
            )
        return latest

    control = capture.start_free_threaded()
    try:
        yield grab
    finally:
        control.stop()


def picture(window=None, identity=None):
    with frames(window, identity) as grab:
        return grab()


def encode(image):
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def stream(window=None, pid=None):
    identity = target(int(window)) if window else None
    if identity and identity[0] != int(pid):
        raise RuntimeError("Window owner changed. Select it again.")
    with frames(window, identity) as grab:
        last = None
        while True:
            start = time.monotonic()
            data = encode(grab())
            payload = data if data != last else b""
            sys.stdout.buffer.write(len(payload).to_bytes(4) + payload)
            sys.stdout.buffer.flush()
            last = data
            time.sleep(max(0, 0.25 - (time.monotonic() - start)))


def is_calculator(hwnd):
    app = target(hwnd)[1].lower()
    if app == "applicationframehost.exe":
        children = []
        win32gui.EnumChildWindows(hwnd, lambda child, _: children.append(child), None)
        return any(owner(h)[1].lower() == "calculatorapp.exe" for h in children)
    return app in ("calculatorapp.exe", "calc.exe")


def calculator(action=None, window=None):
    unlocked()
    if not action:
        return
    if action == "windows":
        return "\n".join(
            "{hwnd}  {app}  {width}x{height} at ({x}, {y})".format(**w)
            for w in windows()
        )
    if action == "select":
        if not 0 < int(window) <= 0xFFFFFFFF:
            raise ValueError("Choose an HWND from the window list.")
        target(int(window))
        return str(window)
    if action == "window":
        for w in windows():
            if is_calculator(w["hwnd"]):
                return str(w["hwnd"])
        raise RuntimeError("Calculator is not visible.")
    hwnd = int(window)
    keys = {str(n): f"num{n}Button" for n in range(10)}
    keys.update(
        {
            "clear": "clearButton",
            "enter": "equalButton",
            "+": "plusButton",
            "-": "minusButton",
            "*": "multiplyButton",
        }
    )
    if (
        action not in keys
        or not is_calculator(hwnd)
        or win32gui.GetForegroundWindow() != hwnd
    ):
        raise RuntimeError("Calculator focus or window changed. Stopping.")
    import pythoncom

    pythoncom.CoInitialize()
    try:
        from pywinauto import Desktop

        app = Desktop(backend="uia").window(handle=hwnd)
        button = app.child_window(
            auto_id=keys[action], control_type="Button"
        ).wrapper_object()
        if win32gui.GetForegroundWindow() != hwnd:
            raise RuntimeError("Calculator lost focus.")
        button.iface_invoke.Invoke()
    finally:
        pythoncom.CoUninitialize()


def synthesize(path, text):
    import pythoncom
    from win32com.client import Dispatch

    pythoncom.CoInitialize()
    try:
        voice = Dispatch("SAPI.SpVoice")
        out = Dispatch("SAPI.SpFileStream")
        out.Open(str(path.resolve()), 3, False)
        try:
            voice.AudioOutputStream = out
            voice.Speak(text, 16)  # SVSFIsNotXML: always read literal text.
        finally:
            out.Close()
            del voice, out
    finally:
        pythoncom.CoUninitialize()


if __name__ == "__main__":
    try:
        stream(*sys.argv[1:])
    except (OSError, ValueError, RuntimeError, pywintypes.error) as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)
