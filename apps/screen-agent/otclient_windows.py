"""Short, interruptible commands for the visible Windows OTClient."""

import asyncio
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

VECTORS = {"right": (-1, 0), "left": (1, 0), "up": (0, 1), "down": (0, -1)}
MAX_STEPS = 12


def motion(before, after, direction):
    """Require agreement from independent map patches, not just changed pixels."""
    import cv2
    import numpy as np

    result = {"movement_confirmed": False, "map_shift_px": None, "matches": 0}
    w, h = before.size
    if after.size != before.size or min(w, h) < 300:
        return result
    a, b = (np.asarray(im.convert("L")) for im in (before, after))
    r = min(w, h) // 16
    reach = min(w, h) // 9
    vx, vy = VECTORS[direction]
    offsets = []
    for xx, yy in (
        (0.38, 0.30),
        (0.62, 0.30),
        (0.38, 0.62),
        (0.62, 0.62),
        (0.5, 0.25),
        (0.5, 0.68),
    ):
        x, y = round(xx * w), round(yy * h)
        tile = a[y - r : y + r, x - r : x + r]
        if tile.std() < 10:
            continue
        zone = b[y - r - reach : y + r + reach, x - r - reach : x + r + reach]
        scores = cv2.matchTemplate(zone, tile, cv2.TM_CCOEFF_NORMED)
        _, peak, _, (i, j) = cv2.minMaxLoc(scores)
        dx, dy = i - reach, j - reach
        if (
            peak >= 0.82
            and peak > scores[reach, reach] + 0.08
            and abs(dx * vy - dy * vx) <= 3
            and dx * vx + dy * vy >= max(8, r // 4)
        ):
            offsets.append((dx, dy))
    for dx, dy in offsets:
        count = sum(abs(i - dx) <= 3 and abs(j - dy) <= 3 for i, j in offsets)
        if count >= 3:
            return {
                "movement_confirmed": True,
                "map_shift_px": [dx, dy],
                "matches": count,
            }
    return result


def viewport(frame):
    """Locate the dark map borders and check the 15 by 11 viewport."""
    import numpy as np

    w, h = frame.size
    band = np.asarray(frame.crop((0, h // 4, w, h // 2)).convert("L"))
    edges = np.flatnonzero((band < 35).mean(axis=0) > 0.96).tolist()
    if len(edges) > 16:
        return None
    boxes = []
    for left in edges:
        for right in edges:
            span = right - left - 1
            if not (
                0.36 * w < span < 0.95 * w and 0.46 * h < span * 11 / 15 < 0.91 * h
            ):
                continue
            # The bottom frame separates the map and chat. The title bar can
            # also be black, so derive the top from the bottom and tile size.
            height = round(span * 11 / 15)
            y = int(h * 0.55)
            lower = np.asarray(frame.crop((left + 1, y, right, h)).convert("L"))
            lines = np.flatnonzero((lower < 22).mean(axis=1) > 0.98) + y
            for bottom in lines.tolist():
                top = bottom - height
                if not 0.012 * h < top < 0.18 * h:
                    continue
                if all(
                    (
                        np.asarray(frame.crop((x, top, x + 1, bottom)).convert("L"))
                        < 35
                    ).mean()
                    > 0.96
                    for x in (left, right)
                ):
                    boxes.append((left + 1, top, span / 15))
                    break
    return boxes[0] if len(boxes) == 1 else None


def tile_shift(before, after, direction, box):
    """Match patches at one *full* tile offset. Reject partial scrolls and animation."""
    import cv2
    import numpy as np

    if before.size != after.size:
        return None
    x0, y0, tile = box
    vx, vy = VECTORS[direction]
    dx, dy = round(vx * tile), round(vy * tile)
    radius = max(10, round(tile * 0.7))
    votes = []
    for col, row in ((4, 3), (10, 3), (4, 8), (10, 8), (7, 2), (7, 9)):
        x, y = round(x0 + tile * col), round(y0 + tile * row)

        def patch(image, x, y, r):
            return np.asarray(image.crop((x - r, y - r, x + r, y + r)).convert("L"))

        a = patch(before, x, y, radius)
        if a.std() < 10:
            continue
        b = patch(after, x + dx, y + dy, radius + 2)
        _, score, _, (i, j) = cv2.minMaxLoc(
            cv2.matchTemplate(b, a, cv2.TM_CCOEFF_NORMED)
        )
        if score < 0.83 or abs(i - 2) > 1 or abs(j - 2) > 1:
            continue
        stationary = patch(after, x, y, radius)
        if score > cv2.matchTemplate(stationary, a, cv2.TM_CCOEFF_NORMED)[0, 0] + 0.08:
            votes.append((dx + i - 2, dy + j - 2))
    if len(votes) >= 3:
        return {
            "movement_confirmed": True,
            "map_shift_px": [round(float(v)) for v in np.median(votes, axis=0)],
            "matches": len(votes),
        }
    return None


@contextmanager
def game(hwnd, stop):
    import win32api
    import win32gui

    from steer_windows import foreground, geometry
    from windows_media import frames

    hwnd = hwnd or win32gui.GetForegroundWindow()
    meta = geometry(hwnd)
    if meta["app"].lower() != "otclient.exe":
        raise ValueError("Focus OTClient first. No input sent.")

    def guard():
        foreground(hwnd)
        if stop is not None and stop.is_set():
            raise RuntimeError("Session ended or command interrupted.")
        if geometry(hwnd) != meta or any(
            win32api.GetAsyncKeyState(k) & 0x8000
            for k in (16, 17, 18, 27, 37, 38, 39, 40, 91, 92, 1, 2)
        ):
            raise RuntimeError("Window changed or input interrupted.")

    guard()
    with frames(hwnd, (meta["pid"], meta["app"])) as grab:
        yield meta, grab, guard


def walk(direction, count, hwnd=None, stop=None):
    if (
        direction not in VECTORS
        or type(count) is not int
        or not 1 <= count <= MAX_STEPS
    ):
        raise ValueError("Specify a direction and 1 to 12 steps.")
    from steer_windows import hotkey

    with game(hwnd, stop) as (meta, grab, guard):
        before = grab()
        box = viewport(before)
        if not box and count > 1:
            raise RuntimeError("Cannot locate the map for consecutive steps.")
        return walk_frames(
            direction,
            count,
            before,
            box,
            grab,
            guard,
            lambda: hotkey(direction, meta["hwnd"]),
            motion,
        )


def walk_frames(direction, count, before, box, grab, guard, press, legacy):
    result = {
        "direction": direction,
        "requested": count,
        "sent": False,
        "sent_count": 0,
        "confirmed": 0,
        "movement_confirmed": False,
        "map_shift_px": None,
        "matches": 0,
        "steps": [],
    }
    try:
        for _ in range(count):
            guard()
            start = time.monotonic()
            press()
            result["sent"] = True
            result["sent_count"] += 1
            last = before
            for delay in (
                (0.20, 0.31, 0.43, 0.56, 0.70, 0.88, 1.1, 1.36) if box else (0.87, 1.25)
            ):
                while (remaining := start + delay - time.monotonic()) > 0:
                    time.sleep(min(0.04, remaining))
                    guard()
                current = grab()
                if current is last:
                    continue
                last = current
                shift = (
                    tile_shift(before, current, direction, box)
                    if box
                    else legacy(before, current, direction)
                )
                if shift and shift["movement_confirmed"]:
                    guard()
                    before = current
                    result["confirmed"] += 1
                    result["steps"].append(
                        {**shift, "ms": round((time.monotonic() - start) * 1000)}
                    )
                    result.update(shift)
                    break
            else:
                result.update(movement_confirmed=False, reason="unconfirmed")
                break
    except (RuntimeError, OSError) as exc:
        if not result["sent"]:
            raise
        result.update(movement_confirmed=False, reason=str(exc))
    return result


@dataclass(frozen=True)
class Row:
    x: int
    y: int
    selected: bool
    name: str = field(default="", compare=False)

    def near(self, other):
        return abs(self.x - other.x) <= 4 and abs(self.y - other.y) <= 3


def battle_rows(image, words, name):
    """Accept a complete name only below a Battle List title and above a life bar."""
    import numpy as np

    wanted = " ".join(name.casefold().split()) if name is not None else None
    if wanted is not None and (not wanted or len(wanted) > 50):
        raise ValueError("Specify the visible monster name.")
    titles = []
    for e in words:
        x, y, r, b = e["rect"]
        label = e["label"].casefold()
        if (
            label == "battle"
            and any(
                w["label"].casefold() == "list"
                and 0 <= w["rect"][0] - r <= b - y
                and abs(w["rect"][1] - y) < (b - y) * 0.5
                for w in words
            )
            or label == "battlelist"
        ):
            titles.append((x, b, b - y))
    if len(titles) != 1:
        return []
    left, top, scale = titles[0]
    if scale < 6:
        return []
    labels = sorted(
        (
            w
            for w in words
            if left - 0.25 * scale <= w["rect"][0] < left + 14 * scale
            and top + scale < w["rect"][1] < top + 42 * scale
        ),
        key=lambda w: w["rect"][1],
    )
    lines = []
    for word in labels:
        if not lines or word["rect"][1] - lines[-1][0]["rect"][1] > 0.52 * scale:
            lines.append([])
        lines[-1].append(word)
    matches = []
    for line in lines:
        line.sort(key=lambda w: w["rect"][0])
        label = " ".join(w["label"].casefold() for w in line)
        if wanted is not None and label != wanted:
            continue
        x, y = line[0]["rect"][:2]
        right = max(w["rect"][2] for w in line)
        bottom = max(w["rect"][3] for w in line)
        if abs(x - left) > 1.5 * scale or right - x < scale:
            continue
        bar = np.asarray(
            image.crop((x, bottom, x + 9 * scale, bottom + scale)).convert("RGB")
        )
        # Require the horizontal black frame and a nonempty coloured health strip.
        if (bar.max(axis=2) < 30).sum(axis=1).max() < 7 * scale or (
            np.ptp(bar, axis=2) > 45
        ).sum() < scale:
            continue
        rgb = np.asarray(image.crop((x, y, right, bottom)).convert("RGB"), dtype=int)
        red = (
            (rgb[:, :, 0] > 155)
            & (rgb[:, :, 0] > rgb[:, :, 1] + 40)
            & (rgb[:, :, 0] > rgb[:, :, 2] + 40)
        )
        matches.append(
            Row((x + right) // 2, (y + bottom) // 2, bool(red.mean() > 0.10), label)
        )
    return matches


def read_battle(image, name):
    from steer_windows import recognize

    w, h = image.size
    start = round(w * 0.75)
    crop = image.crop((start, 0, w, round(h * 0.72)))
    words = asyncio.run(recognize(crop, (start, 0)))
    return battle_rows(image, words, name)


def pick(rows, which):
    if which == "current":
        return next((r for r in rows if r.selected), rows[0] if rows else None)
    if which == "next":
        return next((r for r in rows if not r.selected), None)
    index = ("first", "second", "third", "fourth").index(which)
    return rows[index] if index < len(rows) else None


def fresh(grab, last, guard, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        guard()
        current = grab()
        if current is not last:
            return current
        time.sleep(0.015)
    return None


def loot_message(image, name):
    """A fresh floating loot label corroborates events, not kill ownership."""
    import numpy as np
    from PIL import Image

    from steer_windows import recognize

    w, h = image.size
    crop = image.crop(
        (round(w * 0.30), round(h * 0.396), round(w * 0.63), round(h * 0.48))
    )
    rgb = np.asarray(crop.convert("RGB"))
    white = (rgb.min(axis=2) > 168) & (np.ptp(rgb, axis=2) < 18)
    if white.sum() < 60:
        return False
    mask = Image.fromarray(np.where(white, 0, 255).astype(np.uint8))
    words = asyncio.run(recognize(mask.resize((mask.width * 2, mask.height * 2))))
    text = " ".join(item["label"].casefold() for item in words)
    return bool(
        re.search(r"\bloot of (?:an? )?" + re.escape(name.casefold()) + r"\s*:", text)
    )


def target_row(name, which, grab, guard, click):
    result = {"clicked": False, "target_confirmed": False}
    guard()
    first = grab()
    rows = read_battle(first, name)
    wanted = pick(rows, which)
    if not wanted:
        return result | {"reason": "no_matching_row"}
    if wanted.selected:
        return result | {"reason": "already_selected", "target_confirmed": True}
    second = fresh(grab, first, guard, 0.45)
    if second is None:
        return result | {"reason": "no_fresh_frame"}
    now = read_battle(second, name)
    row = pick(now, which)
    if (
        not row
        or len(now) != len(rows)
        or not row.near(wanted)
        or any(not a.near(b) for a, b in zip(rows, now, strict=True))
    ):
        return result | {"reason": "list_changed"}
    if row.selected:
        return result | {"reason": "already_selected", "target_confirmed": True}
    guard()
    click(row, second)
    result.update(clicked=True, position=[row.x, row.y])
    # An acknowledgement, hover or disappearance is not evidence of a hit.
    last = second
    try:
        for _ in range(5):
            time.sleep(0.075)
            last = fresh(grab, last, guard, 0.32)
            if last is None:
                break
            remaining = read_battle(last, name)
            if any(r.near(row) and r.selected for r in remaining):
                guard()
                return result | {"target_confirmed": True}
            if (
                len(remaining) < len(now)
                and loot_message(last, name)
                and not loot_message(second, name)
            ):
                return result | {
                    "new_loot_message": True,
                    "reason": "selection_unconfirmed",
                }
    except (RuntimeError, OSError):
        pass
    return result | {"reason": "selection_unconfirmed"}


def attack(name, which, hwnd=None, stop=None, *, expected_row=None):
    import win32api
    import win32con

    from steer_windows import point

    with game(hwnd, stop) as (meta, grab, guard):

        def click(row, image):
            if expected_row is not None and not expected_row.near(row):
                raise RuntimeError("Battle List moved. No click sent.")
            data = {**meta, "width": image.width, "height": image.height}
            pos = point(data, row.x, row.y)
            win32api.SetCursorPos(pos)
            guard()
            if win32api.GetCursorPos() != pos or point(data, row.x, row.y) != pos:
                raise RuntimeError("Mouse or target changed.")
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            try:
                time.sleep(0.035)
            finally:
                win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

        return target_row(name, which, grab, guard, click)
