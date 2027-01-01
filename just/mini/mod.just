set positional-arguments
set windows-shell := ["C:/Program Files/Git/bin/bash.exe", "-cu"]
set working-directory := "../.."

# WSL runs the existing SSH and rsync workflow. Only deploy needs a key.
runner := if os() == "windows" { "WSLENV=MINI_HOST wsl.exe --exec bash" } else { "bash" }
deploy_runner := if os() == "windows" { "WSLENV=MINI_HOST:OPENAI_API_KEY wsl.exe --exec bash" } else { "bash" }

# List Mini commands
[default]
default:
    @just --list mini

# Sync code, install and test
deploy:
    {{deploy_runner}} just/mini/mini.sh deploy

# Transfer generated demo speech
prompts:
    {{runner}} just/mini/mini.sh prompts

# Run paid demo on the second Mac
demo expression="37+58":
    {{runner}} just/mini/mini.sh demo "$1"

# Retrieve Mini recordings and transcripts
fetch:
    {{runner}} just/mini/mini.sh fetch

# Ask about Mini screen via SSH (paid)
watch target="display":
    {{runner}} just/mini/mini.sh watch "$1"

# List visible Mini windows without titles
windows:
    {{runner}} just/mini/mini.sh windows

# Explain a Mini window once (paid)
explain target="calculator":
    printf '%s\n' /explain /quit | {{runner}} just/mini/mini.sh watch "$1"

# Read a fetched transcript offline
review run="latest":
    cd apps/screen-agent && uv run --locked python review.py "$1"
