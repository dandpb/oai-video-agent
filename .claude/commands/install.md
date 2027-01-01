---
description: Install the GPT-Live screen agent — macOS prerequisites, uv dependencies, the Calculator helper, API keys, herdr and pi, and offline checks
---

# Install GPT-Live Screen Agent

## Windows

On Windows x64, use WINDOWS.md and the Windows recipes instead of the Mac workflow below. Run `just install` and `just check`. The optional `just agent doctor` checks a frame and a brief microphone sample locally. Never start a billed call as an installation check.

## Purpose

Set up the GPT-Live screen agent on a Mac: check the tools it needs, install the Python dependencies, the two Swift helpers and the steer CLI, confirm the API keys are set, check herdr and pi for voice-started agents, and run the offline checks. This is an interactive, agentic process — ask the user when choices are needed.

## Variables

SOURCE_REPO: The directory this command is running from
APP_DIR: `SOURCE_REPO/apps/screen-agent` (Python app, `pyproject.toml` and `uv.lock`)
DASH_DIR: `SOURCE_REPO/apps/dashboard` (display-only dashboard, standard library only)
ENV_FILE: `SOURCE_REPO/.env` (loaded by the root justfile), template `SOURCE_REPO/.env.example`
HELPERS: `APP_DIR/.data/calculator` and `APP_DIR/.data/screen` (built from `calculator.swift` and `screen.swift` in APP_DIR)
PROMPTS_DIR: `SOURCE_REPO/prompt_engineering/` (prompts the code loads at run time)

## Codebase Structure

```
justfile                 command groups: agent, dash, mini, speech, plus install, check, arch
just/<group>/mod.just    recipes for each group
apps/screen-agent/       GPT-Live session, agent modes (herdr, pi), terminal console
apps/dashboard/          display-only dashboard for a running or recorded session
apps/steer/              Swift CLI that pi agents use to see, click and type
.claude/skills/steer/    the skill that tells pi agents how to use it
prompt_engineering/      live-agent/ and pi-operator/ prompts
app_docs/                architecture animation
```

## Instructions

- Run every check via Bash — do not assume anything is installed.
- Show a status line immediately after each check (pass or fail).
- For auto-installable items, install them without asking.
- For items requiring user input, ask the user with sensible defaults.
- Do NOT read or display API key values — only confirm they are set.
- Never run a paid command: `just agent live`, `live-ipi`, `watch`, `explain`, `demo`, `talk`, `just speech tts|stt|prompts`. Each one opens a billed OpenAI or ElevenLabs session.
- Never run a `just mini` command. They act on a second Mac over SSH.
- Never start a server or session. Do not run `just dash`, `just arch` or `herdr server`.
- Do not create, close or type into herdr workspaces or panes. Only read herdr's status and integrations.
- Stop if the machine is not a Mac on macOS 14 or newer with Xcode command line tools, because screen capture, `say` and the Swift helpers need it.

## Workflow

### Step 1 — Check Prerequisites

Critical (gate on these, stop and guide the user if missing):

1. macOS 14 or newer: `uname -s` must print `Darwin` and `sw_vers -productVersion` must be 14 or higher.
2. uv: `command -v uv`. Install: `curl -LsSf https://astral.sh/uv/install.sh | sh` (https://docs.astral.sh/uv/).
3. just: `command -v just`. Install: `brew install just` (https://just.systems).
4. Swift compiler: `command -v swiftc`. Install the Xcode command line tools: `xcode-select --install`.

Needed for the default agent mode (herdr mode). Warn if missing, the app still runs with `--agents pi` or without agents:

5. herdr: `command -v herdr` and `herdr --version` (0.9.0 or newer). Install: `brew install herdr` (https://herdr.dev).
6. pi coding agent: `command -v pi`. Install from https://github.com/earendil-works/pi. Both agent modes start pi agents.

Optional:

7. Homebrew: `command -v brew`, used for the installs above.
8. ffmpeg: `command -v ffmpeg`. Not required by the app, useful for checking recordings.

### Step 2 — Check Environment

1. If `ENV_FILE` is missing, copy the template: `cp .env.example .env`, then ask the user to fill it in.
2. Confirm each key is set without printing it:
   `grep -q '^OPENAI_API_KEY=.\+' .env && echo "OPENAI_API_KEY set" || echo "OPENAI_API_KEY missing"`
   and the same for `ELEVENLABS_API_KEY`.
3. `OPENAI_API_KEY` is critical: every GPT-Live session needs it. `ELEVENLABS_API_KEY` is optional: only `just speech` uses it.
4. Mention the optional variables without requiring them: `PI_AGENT_MODEL`, `PI_AGENT_THINKING`, `PI_AGENT_COMMAND`, `HERDR_SESSION`, `ELEVENLABS_VOICE_ID` and `MINI_HOST` (second Mac for `just mini`).

### Step 3 — Install Dependencies

1. Run `just install`. It builds the two Swift helpers with `swiftc`, builds `apps/steer` with `swift build` (the first build downloads swift-argument-parser), and runs `uv sync --locked --python 3.12` in `APP_DIR`. uv downloads Python 3.12 if needed.
2. Confirm: `test -x apps/screen-agent/.data/calculator`, `test -x apps/screen-agent/.data/screen`, `test -x apps/steer/.build/release/steer` and `test -d apps/screen-agent/.venv`.
3. Run `apps/steer/.build/release/steer doctor --json` and report whether Accessibility and Screen Recording are granted. Agents need both to operate apps. Do not request or change permissions.
4. The dashboard needs no install. It runs on the standard library with `uv run --no-project`.

### Step 4 — Verify Configuration

1. Prompts exist: `prompt_engineering/live-agent/system-prompt.md`, `backend-prompt-herdr-mode.md`, `backend-prompt-pi-mode.md` and `prompt_engineering/pi-operator/system-prompt.md`.
2. If herdr is installed, check its pi integration: `herdr integration list`. The `pi` integration must be installed, or herdr mode refuses to start because it cannot tell when a pi agent finishes. If missing, ask the user, then run `herdr integration install pi`. Report any integration marked outdated (for example `claude`) and its update command, `herdr integration install <name>`.
3. Check whether a herdr server is running: `herdr status server`. Do not start one. Tell the user that herdr mode needs herdr running, and that a live session uses the herdr session of the pane it runs in.

### Step 5 — Verify Readiness

1. Run the offline checks: `just check`. It runs the screen agent tests and the dashboard tests with fake herdr and fake pi, and makes no paid calls. Report each suite's test count and result.
2. List the commands: `just --list --list-submodules`.
3. Tell the user to grant macOS permissions to the terminal app they use, in System Settings → Privacy & Security: Screen Recording (screen capture), Microphone (`just agent live`) and Accessibility (the Calculator demo). These cannot be checked from here. Recommend headphones for live sessions, because the app has no echo cancellation.

### Step 6 — Report

Show a table with one row per check: name, pass or fail, and the fix for each failure. Cover macOS, uv, just, swiftc, herdr, pi, the pi integration, `.env` and each key, the helpers, the virtual environment, the prompts and `just check`.

State how many checks passed out of the total and whether the app is ready for a paid live session.

Next steps, as commands:

```bash
just check                         # offline tests, free
just dash                          # open the dashboard on the newest run, free
just agent live                    # voice session on the main display, up to two hours (paid)
just agent live display 20 pi      # 20 minutes in pi mode, no herdr needed (paid)
just agent reset                   # close voice-started agents and clear their scratch work, free
```
