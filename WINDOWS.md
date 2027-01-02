# GPT-Live on Windows

Use an unlocked Windows 11 x64 desktop with PowerShell, Git for Windows in its default location, uv, just, Node.js and the [Pi coding agent](https://github.com/earendil-works/pi). The default Pi profile uses the same OpenAI API key as GPT-Live. Sign Pi in separately if you choose a different provider. Allow desktop apps to use the microphone and use headphones.

## Install and check

From the repository root, run these commands in a normal PowerShell window.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
just install
just check
just agent doctor
just agent desktop-check
just dash sample
```

The installer synchronizes locked Python 3.12 dependencies and installs [portable herdr 0.9.5](https://github.com/herdrdev/herdr/releases/tag/v0.9.5) under `apps/screen-agent/.data/herdr` after verifying the ZIP checksum. It installs the Pi integration in your user profile if absent. The Windows recipes expect Git Bash under `C:/Program Files/Git/bin`. Adjust the windows-shell settings if your installation differs.

The tests use a local WebRTC peer and simulated agent workloads. The doctor briefly captures the primary display, receives microphone frames, writes silence to the speaker, checks local speech synthesis and queries Pi state. It reports key presence only. The desktop check clicks and types in a temporary window and verifies its video changes. Let that window retain focus. The dashboard sample replays a bundled recording. None of these commands starts a billed model session.

## Start a session

Set `OPENAI_API_KEY` in the ignored root `.env` or the environment. Existing environment variables take precedence. Your account needs access to [GPT-Live](https://developers.openai.com/api/docs/models/gpt-live-1.2) and the delegation model. Pi may incur separate charges. `ELEVENLABS_API_KEY` is optional for the paid `just speech` commands. Typed questions and the Calculator demo can use local SAPI voices.

```powershell
just agent windows
just agent live display 1 pi
```

The second command shares the primary monitor and microphone with OpenAI for up to one minute. Replace `display` with a numeric window ID to share one application. Keep that window visible. Use `/status`, `/help`, `/agents` or `/quit`. Close sensitive material first. A single-window share limits video capture. Agents can still access files, launch commands and operate other windows with your permissions. Watch their work. Logs, screenshots and audio persist under `apps/screen-agent/.data` after exit.

| Goal | Command |
|---|---|
| Live dashboard in another terminal | `just dash` |
| Typed interaction | `just agent watch display pi` |
| Microphone conversation for 30 seconds | `just agent talk 30` |
| Calculator demo in Standard mode | `just agent demo "37+58"` |
| Explain an open Calculator | `just agent explain calculator` |
| Visible terminal panes | Start `just agent herdr` in another terminal, then `just agent live display 5 herdr` |
| Review the last transcript locally | `just agent review` |
| Inspect local desktop control capabilities | `just agent steer doctor` |

Live, watch, talk, demo and explain are paid. Windows defaults to private Pi processes. Herdr uses Windows named pipes and persistent panes. Define the optional ipi function in the pane's PowerShell profile before using live-ipi. The reset command closes the voice workspace and removes scratch folders. Save work first.

## Test voice commands

Windows Pi sessions keep GPT-Live 1.2 for speech and screen sharing. GPT-6 Luna interprets delegated requests and runs private Pi tasks. The local Pi model registry lives in the ignored `apps/screen-agent/.data/pi-luna` folder. Set `LIVE_BACKEND_MODEL` or `PI_AGENT_MODEL` to override each choice independently. The Pi setting includes the provider, for example `openai/gpt-6-luna`.

Start `just agent live display 5 pi` and speak in Portuguese or English. On speakers the microphone pauses while the agent speaks and for about 300 ms plus output latency afterwards. Let the response finish before speaking. With headphones, set `LIVE_ECHO_GUARD=0` to allow interruptions. The console warns 15 seconds before timeout. The session stops private agents at the deadline and logs late calls as `tool_skipped`.

1. Focus `otclient.exe`, choose clear ground, close menus and release the keyboard. Say “No OTClient, ande um passo para a direita”. The backend should call `otclient_step` directly. The tool sends one extended arrow and checks for a consistent shift in at least three of six map regions. A blocked path, lost focus, repetitive scenery or a stationary camera can yield an unconfirmed result. It measures visible movement, without reading game memory or server coordinates.
2. If the first step succeeded, ask for a step back to the left. In `events.jsonl`, verify opposite `map_shift_px` values and `movement_confirmed=true` for both steps. Do not move manually during the comparison.
3. Say “Abra o dashboard desta aplicação”. The `open_live_dashboard` tool checks the local dashboard HTML and starts the server if needed. It opens the verified address in the default browser. The dashboard runs separately after the voice session ends. Its startup log is in `apps/screen-agent/.data/dashboard-launch.log`.

## OTClient controls

The optional Battle List monitor requests an active display during foreground capture. It releases the request on pause or exit. Its JSON log includes capture health, recovery attempts, selection evidence and the worker exit code. See [monitor diagnostics](apps/screen-agent/TIBIA-INTERACTION.md#diagnosing-a-quiet-monitor).

See [OTClient interaction and verification](apps/screen-agent/TIBIA-INTERACTION.md) for counted walks, voice cancellation, direct Battle List targeting and the optional local monitor. Keep OTClient focused. For a counted walk, compare the number of confirmed steps with the requested count. Do not assume that sending an arrow caused movement.

## Open a Chrome address by voice

Use Windows Pi mode and share the display or the Chrome window. On a shared display, bring the desired Chrome window to the front if several are open. Say “Abra uma nova guia no Chrome com o endereço example ponto com”. The agent uses `open_chrome_url`, opens a new tab, fills the native address bar and reads the value back before pressing Enter. It leaves the clipboard alone.

- Use HTTP or HTTPS addresses. Bare domains default to HTTPS. For local servers, include the protocol and port. For example, with a local test server on port 8088, say “Abra HTTP dois pontos barra barra localhost dois pontos oito zero oito oito barra teste”. Spell unusual paths letter by letter if needed. Check the transcription, since voice recognition may drop a letter.
- For a local diagram, supply the exact existing Windows HTML file path or local file URL. The direct tool rejects network file paths, credentials in the authority, scripts and other protocols. Avoid secret links because the session logs include the transcript and tool arguments.
- Compare the `open_chrome_url` arguments and `address_verified` in `events.jsonl`. A match means Chrome reported the requested document URL. Page content, login state and availability need separate checks. Redirects can leave the exact address unconfirmed. A lost focus check or mismatch before submission stops the action. The Chrome helper has an 18-second timeout.

To reproduce the original typing failure, use a fresh Chrome tab with the address bar focused. A Steer snapshot may show the edit control and multiple page documents focused together. Follow the [Windows Steer guide](.claude/skills/steer/windows.md) to type and verify the field. `just check` covers the duplicate focus report, wrong target, URL mismatch and cancellation without navigating the browser.

## Implementation and limits

The Windows helper uses Graphics Capture for a selected HWND and Pillow for the primary display. It checks the interactive desktop, window and process identity. A minimized or unavailable window stops sharing. Protected surfaces can appear blank. Microphone and speaker must accept 48 kHz mono PCM. Video fits within 1280 × 720. See [the desktop command guide](.claude/skills/steer/windows.md) for UI Automation, input, snapshots and Windows OCR. Install an OCR language pack if necessary. UI Automation support varies by app. Secure desktops and elevated prompts are outside the supported scope.

The optional Mini recipes still target a separate Mac. They use Bash, rsync and SSH in the default WSL distro and require its known-hosts entry, SSH credentials and MINI_HOST. Review the existing remote deployment script before use because it copies credentials to the remote host. Native local features do not need WSL.

## Validation scope

Local checks included a 3840 × 2160 display, changing single-window video, Pi RPC state, Pi startup in a separate herdr session and two sequential terminal commands. A Calculator exercise with stand-in model answers produced 95 for 37 + 58, verified in the video by OCR. The WebRTC test negotiates H.264 and audio with an in-process peer, exercising session events and WAV recording. A separate live Windows test with synthetic Portuguese speech and a real OTClient window verified a right step and a left step, each with a 154-pixel map shift. Headset acoustics, paid speech files, custom shell launchers, remote Mac deployment and macOS hardware remain outside these checks.
