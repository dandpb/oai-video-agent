set dotenv-load := true
set dotenv-override := false
set windows-shell := ["C:/Program Files/Git/bin/bash.exe", "-cu"]
export PYTHONUTF8 := "1"
export PATH := if os() == "windows" { justfile_directory() / "apps/screen-agent/.data/herdr" + ";" + env("PATH") } else { env("PATH") }

# Run GPT-Live on this computer
mod agent 'just/agent'

# Watch a session in the display-only dashboard
mod dash 'just/dash'

# Deploy and run on a second Mac over SSH (MINI_HOST)
mod mini 'just/mini'

# Save speech and transcripts with ElevenLabs
mod speech 'just/speech'

# List command groups
default:
    @just --list

# Open the architecture animation (presented in vview when it is installed)
[windows]
arch:
    start "" app_docs/architecture/live-agent-architecture.svg

[unix]
arch:
    f="{{ justfile_directory() }}/app_docs/architecture/live-agent-architecture.svg"; v="$HOME/.claude/skills/vview/scripts/vview.sh"; if [ -x "$v" ]; then "$v" --present "$f"; else open "$f"; fi

# Install locked dependencies
[windows]
install:
    cd apps/screen-agent && uv sync --locked --python 3.12 && uv run --locked python install_windows.py

[unix]
install: agent::build
    swift build -c release --package-path apps/steer
    cd apps/screen-agent && uv sync --locked --python 3.12

# Run offline checks
check: agent::check dash::check
