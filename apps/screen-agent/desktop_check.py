"""Interactive smoke test. Operates only the temporary edit window it creates."""

import ctypes
import subprocess
import sys
import tempfile
import time
from argparse import Namespace
from contextlib import closing
from pathlib import Path

import win32api as w
import win32con as c
import win32gui as g

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
if len(sys.argv) > 1:
    wc = g.WNDCLASS()
    wc.lpszClassName = "ScreenAgentProbe"
    wc.hInstance = w.GetModuleHandle(None)
    wc.hbrBackground = c.COLOR_WINDOW + 1
    wc.lpfnWndProc = {c.WM_DESTROY: lambda *a: g.PostQuitMessage(0)}
    atom = g.RegisterClass(wc)
    h = g.CreateWindow(
        atom,
        "Screen Agent Probe",
        c.WS_OVERLAPPEDWINDOW,
        300,
        220,
        650,
        300,
        0,
        0,
        wc.hInstance,
        None,
    )
    edit = g.CreateWindow(
        "Edit",
        "",
        c.WS_VISIBLE | c.WS_CHILD | c.WS_BORDER | c.ES_AUTOHSCROLL,
        30,
        90,
        515,
        60,
        h,
        101,
        wc.hInstance,
        None,
    )
    button = g.CreateWindow(
        "Button",
        "Test",
        c.WS_VISIBLE | c.WS_CHILD | c.BS_PUSHBUTTON,
        30,
        12,
        100,
        50,
        h,
        102,
        wc.hInstance,
        None,
    )
    g.ShowWindow(h, c.SW_SHOW)
    g.UpdateWindow(h)
    g.SetForegroundWindow(h)
    g.SetFocus(button)
    print(h, edit, flush=True)
    g.PumpMessages()
    sys.exit(0)
import media
import steer_windows as s

prev = w.GetCursorPos()
proc = subprocess.Popen([sys.executable, __file__, "fixture"], stdout=-1, text=True)
try:
    hwnd, field = map(int, proc.stdout.readline().split())
    time.sleep(0.4)
    s.foreground(hwnd)
    with tempfile.TemporaryDirectory() as d:
        s.STORE = Path(d)

        def act(cmd, **kw):
            return s.dispatch(
                Namespace(
                    command=cmd,
                    **(
                        dict(
                            value=None,
                            app=str(hwnd),
                            snapshot=None,
                            on=None,
                            x=None,
                            y=None,
                            button="left",
                            into=None,
                            ocr=False,
                            ax_only=False,
                        )
                        | kw
                    ),
                )
            )

        with closing(media.Feed(str(hwnd))) as feed:
            first = feed.grab()
            snap = act("see")
            print("capture", len(first), snap["width"], snap["height"], snap["rect"])
            elem = next(e for e in snap["elements"] if e["role"] == "Edit")
            act("click", on=elem["id"], snapshot=snap["snapshot"])
            time.sleep(0.25)
            snap = act("see", ax_only=True)
            assert act("focus")["focused"][0]["id"] == elem["id"]
            act(
                "type", value="Windows + 42", into=elem["id"], snapshot=snap["snapshot"]
            )
            time.sleep(0.55)
            second = feed.grab()
            assert first != second, "unchanged stream"
            assert g.SendMessage(field, c.WM_GETTEXTLENGTH, 0, 0) == 12
            print("clicked, typed, changed stream", len(second))
            act("hotkey", value="ctrl+a", snapshot=snap["snapshot"])
            act("hotkey", value="backspace", snapshot=snap["snapshot"])
            time.sleep(0.2)
            assert g.SendMessage(field, c.WM_GETTEXTLENGTH, 0, 0) == 0
            print("hotkeys confirmed")
finally:
    if proc.poll() is None:
        proc.terminate()
    proc.wait()
    proc.stdout.close()
    w.SetCursorPos(prev)
