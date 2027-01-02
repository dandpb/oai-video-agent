"""Opt-in, foreground-only monster selection. Hold Escape in OTClient to exit."""

import argparse
import json
import re
import threading
import time
from pathlib import Path

from otclient_windows import attack, read_battle, viewport


def catalogue(folder):
    """Read literal attackable monster names without executing Lua."""
    names = set()
    for path in folder.rglob("*.lua"):
        text = path.read_text(encoding="utf8", errors="replace")
        match = re.search(r'Game\.createMonsterType\("([^"]+)"', text)
        if match and re.search(r"(?m)^\s*attackable\s*=\s*true\b", text):
            names.add(match[1].casefold())
    if not names:
        raise ValueError("No attackable monster names found in this directory.")
    return names


def log(event, **fields):
    print(
        json.dumps({"time": time.strftime("%H:%M:%S"), "event": event, **fields}),
        flush=True,
    )


class Battle:
    def __init__(self, names):
        self.names = names
        self.pending = None
        self.previous = None

    def choose(self, rows):
        candidates = [row for row in rows if row.name in self.names]
        key = tuple(row.name for row in candidates)
        if key != self.previous:
            log("battle", targets=key)
            self.previous = key
        if not candidates or any(row.selected for row in rows):
            self.pending = None
            return None
        if self.pending == key:
            return None
        return candidates[0]


def watch(hwnd, names, stop_file=None):
    import win32api
    import win32event
    import win32gui

    from windows_media import frames, owner

    identity = owner(hwnd)
    if identity[1].casefold() != "otclient.exe":
        raise ValueError("Select an OTClient window.")
    mutex = win32event.CreateMutex(None, False, f"Local\\ScreenAgentBattle{hwnd}")
    if win32event.WaitForSingleObject(mutex, 0) == win32event.WAIT_TIMEOUT:
        raise RuntimeError("Battle monitor already running for this window.")
    stop = threading.Event()
    battle = Battle(names)

    def active():
        return win32gui.GetForegroundWindow() == hwnd and not win32gui.IsIconic(hwnd)

    def cancel():
        while not stop.wait(0.04):
            if (
                (active() and win32api.GetAsyncKeyState(27) & 0x8000)
                or not win32gui.IsWindow(hwnd)
                or (stop_file and stop_file.exists())
            ):
                stop.set()

    threading.Thread(target=cancel, daemon=True).start()
    log("started", hwnd=hwnd, names=len(names))
    try:
        while not stop.is_set() and owner(hwnd) == identity:
            if not active():
                log("paused")
                while not stop.wait(0.15) and not active():
                    pass
                continue
            try:
                with frames(hwnd, identity) as grab:
                    log("watching")
                    while active() and not stop.wait(0.17):
                        image = grab()
                        row = battle.choose(read_battle(image, None))
                        if (
                            not row
                            or not viewport(image)
                            or not active()
                            or stop.is_set()
                        ):
                            continue
                        start = time.perf_counter()
                        result = attack(
                            row.name, "current", hwnd, stop, expected_row=row
                        )
                        log(
                            "attack",
                            monster=row.name,
                            ms=round((time.perf_counter() - start) * 1000),
                            **result,
                        )
                        if result["clicked"]:
                            battle.pending = battle.previous
            except (OSError, RuntimeError) as exc:
                if not stop.is_set():
                    log("skipped", reason=str(exc))
                    stop.wait(0.4)
    finally:
        stop.set()
        win32event.ReleaseMutex(mutex)
        log("stopped")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hwnd", type=int)
    parser.add_argument("monsters", type=Path)
    parser.add_argument("--stop-file", type=Path)
    args = parser.parse_args()
    watch(args.hwnd, catalogue(args.monsters), args.stop_file)
