#!/bin/bash
set -euo pipefail
host=${MINI_HOST:?Set MINI_HOST=user@host in .env to use a second Mac}
dir=Docs/projects/oai-video-agent
transport="ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=6"
remote() { $transport "$host" "$@"; }
run() { remote "cd $dir && just $*"; }
case "$1" in
    deploy)
        remote "umask 077; mkdir -p $dir/apps/screen-agent/.data/prompts"
        rsync -az -e "$transport" --exclude='.ruff_cache' --exclude='.venv' --exclude='.data' --exclude='.build' --exclude='__pycache__' \
          --exclude='.env' --exclude='.DS_Store' apps prompt_engineering just justfile .gitignore .env.example "$host:$dir/"
        for file in README.md .claude/commands/prime.md .claude/skills/steer/SKILL.md .claude/skills/steer/windows.md; do
            if [[ -f "$file" ]]; then
                rsync -azR -e "$transport" "$file" "$host:$dir/"
            fi
        done
        : "${OPENAI_API_KEY:?Missing OpenAI key}"
        printf 'OPENAI_API_KEY=%s\n' "$OPENAI_API_KEY" | remote "cd $dir && umask 077 && cat > .env.tmp && mv .env.tmp .env"
        run install
        run check
        ;;
    prompts)
        rsync -az -e "$transport" apps/screen-agent/.data/prompts/{open,solve,result}.mp3 "$host:$dir/apps/screen-agent/.data/prompts/"
        ;;
    windows) run agent windows ;;
    demo)
        [[ "$2" =~ ^[0-9]{1,2}[+*-][0-9]{1,2}$ ]] || { echo 'Use an expression like 37+58' >&2; exit 2; }
        run agent demo "'$2'"
        ;;
    watch)
        [[ "$2" =~ ^(display|calculator|[1-9][0-9]{0,9})$ ]] || { echo 'Choose display, calculator or a window ID.' >&2; exit 2; }
        run agent watch "$2"
        ;;
    fetch)
        mkdir -p apps/screen-agent/.data/mini
        rsync -az -e "$transport" "$host:$dir/apps/screen-agent/.data/runs/" apps/screen-agent/.data/mini/
        ;;
    *) exit 2 ;;
esac
