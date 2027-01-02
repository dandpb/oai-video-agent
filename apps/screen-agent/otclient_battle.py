"""Opt-in, foreground-only monster selection. Hold Escape in OTClient to exit."""

import argparse
import json
import os
import re
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from otclient_windows import BattleReader, attack, viewport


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


@contextmanager
def display_request(set_state):
    """Hold only this worker thread's display request while capturing the game."""
    continuous = 0x80000000
    display_required = 0x00000002
    acquired = set_state(continuous | display_required)
    if not acquired:
        log("display_request_failed")
    try:
        yield
    finally:
        if acquired:
            set_state(continuous)


class FrameHealth:
    def __init__(self):
        self.last = None
        self.changed = 0

    def fresh(self, image, now):
        if image is not self.last:
            self.last, self.changed = image, now
            return True
        if now - self.changed >= 3:
            raise RuntimeError("stale capture, reopen stream")
        return False


class Battle:
    def __init__(self, names):
        self.names = names
        self.pending = None
        self.previous = None
        self.confirmed = False
        self.misses = 0
        self.failed_at = None
        self.retried = False

    def record(self, result):
        if result["clicked"]:
            self.pending = self.previous
            self.confirmed = result["target_confirmed"]
            self.failed_at = None if self.confirmed else time.monotonic()
            self.misses = 0

    def choose(self, rows):
        candidates = [row for row in rows if row.name in self.names]
        key = tuple(row.name for row in candidates)
        if key != self.previous:
            log("battle", targets=key)
            self.previous = key
        if any(row.selected for row in rows):
            self.pending = key
            self.confirmed = True
            self.retried = False
            self.misses = 0
            return None
        if not candidates:
            # One transient OCR miss is not evidence the fight ended.
            self.misses += 1
            if self.misses >= 2:
                self.pending = None
            return None
        if self.pending == key:
            self.misses += 1
            if self.misses < 2:
                return None
            if not self.confirmed:
                if (
                    self.retried
                    or self.failed_at is None
                    or time.monotonic() - self.failed_at < 1.5
                ):
                    return None
                self.retried = True
                log("retry", reason="selection_unconfirmed")
        else:
            self.retried = False
        return candidates[0]


def watch(hwnd, names, stop_file=None):
    import ctypes

    import pywintypes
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
    reader = BattleReader()
    reason = "error"
    status = "started"
    checked = 0
    map_missing = False
    last_beat = time.monotonic()
    retry_delay = 0.4

    def active():
        return win32gui.GetForegroundWindow() == hwnd and not win32gui.IsIconic(hwnd)

    def cancel():
        nonlocal reason
        while not stop.wait(0.04):
            if not win32gui.IsWindow(hwnd):
                reason = "window_closed"
            elif active() and win32api.GetAsyncKeyState(27) & 0x8000:
                reason = "escape"
            elif stop_file and stop_file.exists():
                reason = "stop_file"
            else:
                continue
            stop.set()

    def heartbeat():
        nonlocal last_beat
        now = time.monotonic()
        if now - last_beat >= 15:
            log(
                "heartbeat",
                state=status,
                frames=checked,
                panel=reader.region is not None,
                map_missing=map_missing,
            )
            last_beat = now

    threading.Thread(target=cancel, daemon=True).start()
    log("started", hwnd=hwnd, names=len(names), pid=os.getpid())
    try:
        while not stop.is_set():
            heartbeat()
            if not active():
                if status != "paused":
                    status = "paused"
                    log(status, reason="not_foreground")
                stop.wait(0.15)
                continue
            try:
                if owner(hwnd) != identity:
                    reason = "owner_changed"
                    break
                health = FrameHealth()
                with (
                    frames(hwnd, identity) as grab,
                    display_request(ctypes.windll.kernel32.SetThreadExecutionState),
                ):
                    # Reopening a frozen window also delivers one old frame.
                    # Require a second delivery before treating the stream as live.
                    status = "warming_up"
                    health.fresh(grab(), time.monotonic())
                    while active() and not stop.wait(0.05):
                        heartbeat()
                        image = grab()
                        if not health.fresh(image, time.monotonic()):
                            continue
                        if status != "watching":
                            status = "watching"
                            retry_delay = 0.4
                            log(status)
                        checked += 1
                        start = time.perf_counter()
                        rows = reader(image, None)
                        if reader.region is None:
                            continue
                        row = battle.choose(rows)
                        if not row:
                            map_missing = False
                            continue
                        if not viewport(image):
                            if not map_missing:
                                log("skipped", reason="map_not_found")
                            map_missing = True
                            continue
                        map_missing = False
                        if not active() or stop.is_set():
                            continue
                        result = attack(
                            row.name,
                            "current",
                            hwnd,
                            stop,
                            stream=grab,
                            reader=reader,
                            initial=(image, rows),
                        )
                        battle.record(result)
                        log(
                            "attack",
                            monster=row.name,
                            ms=round((time.perf_counter() - start) * 1000),
                            **result,
                        )
            except (OSError, RuntimeError, pywintypes.error) as exc:
                if not stop.is_set():
                    status = "recovering"
                    log(
                        status,
                        error=type(exc).__name__,
                        reason=str(exc),
                        retry_s=retry_delay,
                    )
                    stop.wait(retry_delay)
                    retry_delay = min(retry_delay * 2, 8)
    finally:
        stop.set()
        win32event.ReleaseMutex(mutex)
        log("stopped", reason=reason, frames=checked)


def worker(hwnd, monsters, stop_file):
    import faulthandler

    faulthandler.enable()
    watch(hwnd, catalogue(monsters), stop_file)


def supervise(hwnd, monsters, stop_file):
    """Keep a separate exit record even if a native library terminates Python."""
    from multiprocessing import Process

    process = Process(target=worker, args=(hwnd, monsters, stop_file), daemon=True)
    process.start()
    try:
        process.join()
    finally:
        if process.is_alive():
            process.terminate()
            process.join()
        code = process.exitcode
        log(
            "exit",
            pid=process.pid,
            code=code,
            win32_status=f"0x{code & 0xFFFFFFFF:08X}",
        )
    return code


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hwnd", type=int)
    parser.add_argument("monsters", type=Path)
    parser.add_argument("--stop-file", type=Path)
    args = parser.parse_args()
    raise SystemExit(supervise(args.hwnd, args.monsters, args.stop_file))
