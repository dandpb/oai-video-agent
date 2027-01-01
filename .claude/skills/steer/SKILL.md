---
name: steer
description: Operate Windows or macOS through screenshots, accessibility controls, mouse and keyboard events, and OCR. Use for any task that involves apps, windows or anything on screen.
---

# Steer

On Windows, follow [the Windows commands](windows.md) and use the project's Python interpreter. The Swift instructions below are for macOS only.

Use Steer to observe and operate this Mac. It requires macOS 14+ and uses ScreenCaptureKit.

The binary is `apps/steer/.build/release/steer` in this repository, whose root is three folders above this skill's folder. Every `steer` command below means that binary, so call it by its absolute path. If it does not exist, run `swift build -c release --package-path <repository root>/apps/steer`.

## Check capabilities

Run `steer doctor --json` before UI actions.

`doctor` reports Accessibility and Screen Recording separately. `doctor --request --json` asks macOS for missing permissions. If user interaction is needed, name the blocked capability. Never modify TCC databases or treat a permission prompt as granted.

- Default `see` requires Screen Recording. A denied capture fails with JSON and a nonzero exit, without a misleading fallback image.
- `see --ax-only --json` explicitly reads Accessibility without taking a screenshot. Use when it satisfies the user’s task; report this evidence accurately. For a visual-only evaluation, capture access remains required.
- `see --ocr` adds Apple Vision OCR to the tree. This is useful when controls expose incomplete text. Electron apps vary; do not assume their Accessibility trees are always empty.

## Observe, act, verify

1. Read `steer help <command>` before using unfamiliar flags. Use `--json` for machine-readable results.
2. Check `screens` and `apps`; inspect the relevant display(s). Activate the intended app and verify its current state.
3. Read the returned screenshot using an image viewer. Also inspect the Accessibility/OCR elements when available.
4. Perform one UI action, then capture and inspect the result before the next dependent action. `ok: true` means the event was dispatched; it does not prove the intended UI change.
5. Prefer IDs from a fresh snapshot and pass `--snapshot ID`. An empty observation invalidates old targets; missing explicit snapshots and ambiguous labels fail.
6. Before typing or clearing, confirm the intended field with `focus`. After focusing a different field, check focus again. Use `type --into ID` only for an observed editable target, then verify the resulting content.
7. Report what was actually observed, including any remaining blocker. Distinguish screenshot reading, Apple Vision OCR, Accessibility text, and values calculated from displayed figures.

Use temporary artifacts for tests. Preserve the user's data and clipboard; restore test state where practical. A UI-control request is not authorization to change unrelated settings.

## Process lifecycle and cleanup

Each `steer` command is one-shot and must exit when its work finishes or fails. Capture and app-launch operations enforce a 15-second timeout (`ScreenCaptureKit`/`replayd`), and `steer` terminates explicitly via `Foundation.exit` after flushing output so AppKit/ReplayKit runloops cannot keep the process alive in the background.

If a `steer` command is interrupted, check for a leftover process with `pgrep -fl steer` and end that specific PID. If `see` or `ocr` times out repeatedly, inspect the CPU usage of `/usr/libexec/replayd`.

## Coordinates

Element coordinates and bare `click --x/--y` are **global screen points**, with a top-left origin. Negative coordinates are valid for other displays.

Screenshot pixels are different, especially on Retina displays and cropped app captures:

- `click --x PIXEL_X --y PIXEL_Y --snapshot ID` converts original screenshot pixels using that capture's saved geometry.
- `click --x PIXEL_X --y PIXEL_Y --screen INDEX` converts full-display pixels using current display geometry.
- `click --on O1 --snapshot ID` uses an already-converted OCR target. Do not rescale it again.
- `drag` supports the same mapping. Do not combine `--screen` with a pixel `--snapshot`.
- If the image viewer resized a screenshot, scale your measured position back to its original `pixelWidth`/`pixelHeight` first.

Offline `ocr --image path` returns image pixels, never live click targets. Capture again after windows move, displays change, or the user intervenes.

## Common commands

```bash
steer doctor --json
steer screens --json
steer apps --json
steer apps activate "System Settings" --json
steer see --app "System Settings" --json
steer click --on B3 --snapshot SNAPSHOT_ID --json
steer focus --json
steer type 'search text' --into T1 --snapshot SNAPSHOT_ID --json
steer hotkey return --json
steer ocr --app "System Settings" --store --json
steer find 'Storage' --snapshot SNAPSHOT_ID --json
steer wait --for 'Storage' --app "System Settings" --timeout 10 --json
```

`window`, `scroll`, `drag`, and `clipboard` are available; consult their help. `wait` searches Accessibility labels and values and does not create a new screenshot. Capture and OCR return a `screenshot` path.

For building and the tested command contract, see `apps/steer/README.md`.
