# Steer on Windows

From the repository root run `just agent steer` followed by the command below. From any other directory, use the absolute paths to `apps/screen-agent/.venv/Scripts/python.exe` and `apps/screen-agent/steer_windows.py` under the repository root (three parents above this skill folder). Pass literal arguments without shell expansion. Output is JSON. Bound each invocation to 20 seconds.

Pi uses Git Bash on Windows. Use the project virtual environment and forward slashes. Avoid cmd.exe syntax such as `cd /d`. The activation syntax is `apps activate HWND`. To inspect focus, use `focus --app HWND`.

For a requested Chrome address, prefer the live `open_chrome_url` tool when available. In Steer, use a fresh snapshot after `hotkey ctrl+t` for a new tab or `hotkey ctrl+l` for the current address bar. Chrome can report several focused documents alongside the focused `OmniboxViewViews` edit. Use `type "URL" --into EID --snapshot ID` with that edit's ID. Wait for `address_entered=true`. This only fills the bar. For an explicit navigation request, inspect again, press Enter with a fresh snapshot and verify the resulting page. Stop on mismatch or loss of focus. Do not use the clipboard as a fallback.

For a single requested OTClient step use `hotkey right --snapshot ID` or the requested arrow with a fresh focused game snapshot. Report movement only when `movement_confirmed` is true. If unconfirmed, stop and report that result. Never repeat a step without a new request.

1. Run `doctor`, `screens` and `apps`. Select the requested numeric HWND, especially when apps share a process name. Use `apps activate HWND` and verify focus. If activation is denied, ask the user to focus the window.
2. Run `see --app HWND --ocr`. Read the screenshot and inspect the controls. To get the UI Automation tree alone, use `see --app HWND --ax-only`. An empty observation or inaccessible desktop is a reason to stop. Never bypass locked desktops or elevated prompts.
3. Use the returned snapshot ID within two minutes. Try `find "label" --snapshot ID`, then `click --on E3 --snapshot ID`. OCR words have O-prefixed IDs. Coordinates in `click --x X --y Y --snapshot ID` are original screenshot pixels. `drag` adds `--to-x X --to-y Y`. `scroll -2 --on E3 --snapshot ID` scrolls down.
4. Inspect after each action. Before typing, check `focus --app HWND` and take a fresh snapshot showing that field focused. Use `type "text" --into E3 --snapshot ID` or `hotkey ctrl+a --snapshot ID`. Never type credentials. Dispatch success alone does not confirm an effect.
5. Other commands include `wait --for "label" --app HWND --timeout 5`, `ocr --image FILE` (offline pixels only), `window maximize --app HWND`, `window move --app HWND --x X --y Y` (desktop pixels) and `clipboard get` or `clipboard set "text"` only if requested. Respect the user's clipboard, files and settings. Stop for confirmation before sending, purchasing, deleting or submitting.
