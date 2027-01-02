set working-directory := "../../apps/screen-agent"
set positional-arguments
set windows-shell := ["C:/Program Files/Git/bin/bash.exe", "-cu"]

default_mode := if os() == "windows" { "pi" } else { "herdr" }

# Check Windows devices locally without opening a paid session
[windows]
doctor:
    uv run --locked python doctor_windows.py

# Select visible catalogue monsters in one foreground OTClient. Hold Esc to stop.
[windows]
battle hwnd monsters:
    uv run --locked python otclient_battle.py "$1" "$2"

# Start or attach to the Windows terminal workspace
[windows]
herdr:
    .data/herdr/herdr.exe

# List agent commands
[default]
default:
    @just --list agent

# Run a visible temporary window and verify input and changing video locally
[windows]
desktop-check:
    uv run --locked python desktop_check.py

# Run the Windows desktop CLI
[windows]
steer *args:
    uv run --locked python steer_windows.py "$@"

[windows]
build:
    uv sync --locked --python 3.12

# Build the macOS Calculator and screen stream helpers
[unix]
build:
    mkdir -p .data
    swiftc calculator.swift -o .data/calculator
    swiftc screen.swift -o .data/screen

# Test without connecting to paid services
check:
    uv run --locked python -m unittest discover -s tests -v

# Run paid Calculator demo
demo expression="37+58":
    uv run --locked python agent.py demo "$1"

# Share main display and microphone (paid)
talk seconds="300":
    uv run --locked python agent.py talk "$1"

# Speak or type about screen, run agents by voice in herdr or pi mode. Standby after 30 quiet seconds, --standby 0 turns it off (paid)
live target="display" minutes="120" agents=default_mode *options:
    t="$1"; m="$2"; a="$3"; shift 3; uv run --locked python agent.py live "$t" "$m" --agents "$a" "$@"

# Same as live, with voice-started agents booted by your ipi shell function (paid)
live-ipi target="display" minutes="120" *options:
    t="$1"; m="$2"; shift 2; uv run --locked python agent.py live "$t" "$m" --agents herdr --pi ipi "$@"

# Close voice-started agents in herdr and delete their scratch work, so names are free again
reset *options:
    uv run --locked python agent.py reset "$@"

# Ask typed questions about screen (paid)
watch target="display" agents=default_mode:
    uv run --locked python agent.py watch "$1" --agents "$2"

# Explain one local window once (paid)
explain target="calculator":
    printf '%s\n' /explain /quit | uv run --locked python agent.py watch "$1" --agents "{{default_mode}}"

# Read a local transcript offline
review run="latest":
    uv run --locked python review.py --local "$1"

# List visible windows by application
windows:
    uv run --locked python agent.py windows
