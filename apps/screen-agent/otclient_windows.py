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
    if not boxes:
        return None
    # A dark map tile touching a thin border can add a second adjacent
    # edge. Only collapse fits whose outer boundaries agree within 2 px.
    best = max(boxes, key=lambda box: box[2])
    x, y, tile = best
    if any(
        abs(left - x) > 2
        or abs(top - y) > 2
        or abs((left + 15 * size) - (x + 15 * tile)) > 2
        for left, top, size in boxes
    ):
        return None
    return best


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
def game(hwnd, stop, *, stream=None, interval_ms=100):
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
    if stream is not None:
        yield meta, stream, guard
    else:
        with frames(hwnd, (meta["pid"], meta["app"]), interval_ms=interval_ms) as grab:
            yield meta, grab, guard


def walk(direction, count, hwnd=None, stop=None):
    if (
        direction not in VECTORS
        or type(count) is not int
        or not 1 <= count <= MAX_STEPS
    ):
        raise ValueError("Specify a direction and 1 to 12 steps.")
    from steer_windows import hotkey

    with game(hwnd, stop, interval_ms=50) as (meta, grab, guard):
        before = fresh(grab, grab(), guard, 0.55)
        if before is None:
            raise RuntimeError("No fresh OTClient frame. No key sent.")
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


def step_frames(start, box, grab, guard):
    for delay in (0.15,) if box else (0.87, 1.25):
        while (remaining := start + delay - time.monotonic()) > 0:
            time.sleep(min(0.04, remaining))
            guard()
        yield grab()
    while box and time.monotonic() < start + 1.36:
        time.sleep(0.012)
        guard()
        yield grab()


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
            # Only run the matcher on a new capture. A late frame should not
            # have to wait for the next animation checkpoint.
            for current in step_frames(start, box, grab, guard):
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


def battle_title(words):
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
    return titles[0] if len(titles) == 1 and titles[0][2] >= 6 else None


def battle_rows(image, words, name):
    """Accept a complete name only below a Battle List title and above a life bar."""
    import numpy as np

    wanted = " ".join(name.casefold().split()) if name is not None else None
    if wanted is not None and (not wanted or len(wanted) > 50):
        raise ValueError("Specify the visible monster name.")
    title = battle_title(words)
    if title is None:
        return []
    left, top, scale = title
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
            image.crop((x, bottom, x + 9 * scale, bottom + scale + 2)).convert("RGB")
        )
        # Require the horizontal black frame and a nonempty coloured health strip.
        # The strip fills from the left even when only a few HP remain.
        edge = (bar.max(axis=2) < 35).sum(axis=1) >= 7 * scale
        ink = (np.ptp(bar[:, : max(6, scale // 2)], axis=2) > 45).any(axis=1)
        if not any(
            ink[i + 1 : i + 1 + scale // 2].sum() >= 2 for i in np.flatnonzero(edge)
        ):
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


def health_bars(im, title):
    import numpy as np

    x, y, s = title
    x0 = max(0, x - 2 * s)
    y0 = y + s
    rgb = np.array(
        im.crop(
            (x0, y0, min(im.width, x + 17 * s), min(im.height, y + 42 * s))
        ).convert("RGB")
    )
    black = (rgb[:, :, 0] < 36) & (rgb[:, :, 1] < 36) & (rgb[:, :, 2] < 36)
    mask = np.ptp(rgb[:, : 4 * s], axis=2) > 45
    # A health bar has a long dark border and a coloured strip at its left edge.
    seen = -100
    for top in np.flatnonzero(black.sum(axis=1) > 7 * s):
        if top - seen < s:
            continue
        starts = np.flatnonzero(
            black[top, : 4 * s]
            & (mask[top + 1 : top + 1 + s // 2, : 4 * s].sum(axis=0) >= 2)
        )
        for ix in starts:
            if (
                black[top, ix : ix + 7 * s].sum() < 7 * s - 2
                or black[top, max(0, ix - s // 2) : ix].sum() > s // 3
            ):
                continue
            seen = top
            yield (int(ix + x0), int(top + y0))
            break


def read_labels(im, title, loc):
    """Read isolated names as one OCR batch, leaving out the monster icons."""
    import numpy as np
    from PIL import Image

    from steer_windows import recognize

    s = title[2]
    if not loc:
        return []
    stride = round(2.5 * s)
    out = Image.new("L", (15 * s, stride * len(loc)), 255)
    for idx, (x, y) in enumerate(loc):
        a = np.asarray(
            im.crop((x - s // 2, y - round(s * 1.60), x + 12 * s, y - 1)).convert("RGB")
        )
        tile = Image.fromarray(np.where(a.max(axis=2) > 100, 0, 255).astype("uint8"))
        out.paste(tile, (s, idx * stride + s // 2))
    ws = asyncio.run(recognize(out.resize((out.width * 2, out.height * 2))))
    lines = [[] for _ in loc]
    for w in ws:
        idx = w["rect"][1] // (stride * 2)
        if 0 <= idx < len(lines):
            lines[idx].append(w["label"])
    return [" ".join(line) for line in lines]


def aligned_rows(image, title, rows):
    """Use the pixel positions of health bars instead of noisy OCR box centres."""
    import numpy as np

    scale = title[2]
    bars = list(health_bars(image, title))
    labels = None
    result = []
    for i, (x, top) in enumerate(bars):
        y = top - round(0.85 * scale)
        row = next((r for r in rows if abs(y - r.y) <= scale * 0.50), None)
        if row is None or any(len(part) == 1 for part in row.name.split()):
            if labels is None:
                labels = read_labels(image, title, bars)
            name = labels[i].strip().casefold()
        else:
            name = row.name
        # Anchor the click inside the start of the label. The full red label
        # remains visible even if OCR splits a selected name into fragments.
        patch = np.asarray(
            image.crop((x, y - scale // 2, x + 3 * scale, y + scale // 2)).convert(
                "RGB"
            ),
            dtype=int,
        )
        red = (
            (patch[:, :, 0] > 155)
            & (patch[:, :, 0] > patch[:, :, 1] + 40)
            & (patch[:, :, 0] > patch[:, :, 2] + 40)
        )
        selected = bool(red.mean() > 0.065 or (row and row.selected))
        if name or selected:
            result.append(Row(x + scale, y, selected, name))
    return result


class BattleReader:
    """Cache only the panel bounds. Re-read the heading and names on every frame."""

    def __init__(self):
        self.region = None

    def __call__(self, image, name):
        from steer_windows import recognize

        w, h = image.size
        wide = (round(w * 0.75), 0, w, round(h * 0.72))
        region = self.region
        if not region or region[2] > w or region[3] > h:
            region = (w - round(w / 6), 0, w, min(h, round(w / 4)))
        self.region = None
        for box in (region, wide):
            words = asyncio.run(recognize(image.crop(box), box[:2]))
            title = battle_title(words)
            if not title:
                continue
            x, y, scale = title
            # Leave enough neighbouring context for Windows OCR, especially
            # for the low-contrast grey labels below the first row.
            width = min(w, max(round(w / 6), 24 * scale))
            height = min(h, max(round(w / 4), 48 * scale))
            left = max(0, min(w - width, x - 5 * scale))
            top = max(0, min(h - height, y - 5 * scale))
            self.region = (left, top, left + width, top + height)
            rows = aligned_rows(image, title, battle_rows(image, words, None))
            if name is None:
                return rows
            wanted = " ".join(name.casefold().split())
            if not wanted or len(wanted) > 50:
                raise ValueError("Specify the visible monster name.")
            return [r for r in rows if r.name == wanted]
        return []


def read_battle(image, name):
    return BattleReader()(image, name)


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


def target_row(name, which, grab, guard, click, *, reader=None, initial=None):
    result = {"clicked": False, "target_confirmed": False}
    guard()
    read = reader or read_battle
    if initial is None:
        first = grab()
        rows = read(first, name)
    else:
        first, visible = initial
        rows = [r for r in visible if r.name == name]
    wanted = pick(rows, which)
    if not wanted:
        return result | {"reason": "no_matching_row"}
    if wanted.selected:
        return result | {"reason": "already_selected", "target_confirmed": True}
    second = fresh(grab, first, guard, 0.45)
    if second is None:
        return result | {"reason": "no_fresh_frame"}
    if initial is None:
        now = read(second, name)
    else:
        # A different monster may have been selected between monitor ticks.
        current = read(second, None)
        if any(r.selected for r in current):
            return result | {"reason": "selection_changed"}
        if [r.name for r in current] != [r.name for r in visible]:
            return result | {"reason": "list_changed"}
        now = [r for r in current if r.name == name]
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
            time.sleep(0.035)
            last = fresh(grab, last, guard, 0.32)
            if last is None:
                break
            remaining = read(last, name)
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


def attack(
    name, which, hwnd=None, stop=None, *, stream=None, reader=None, initial=None
):
    import win32api
    import win32con

    from steer_windows import point

    with game(hwnd, stop, stream=stream) as (meta, grab, guard):

        def click(row, image):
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

        return target_row(
            name,
            which,
            grab,
            guard,
            click,
            reader=reader or BattleReader(),
            initial=initial,
        )
