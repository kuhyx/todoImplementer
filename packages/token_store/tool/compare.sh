#!/bin/bash
# compare.sh [python]: both versions of the pass over a copy of real transcripts,
# and then the tables that differ. The copy, a fake home, and both stores stay in
# ~/.cache/token-compare; `python` runs the Python version again too.
set -euo pipefail
real=$HOME work=$HOME/.cache/token-compare
home=$work/home
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
if [[ ! -d $home ]]; then
    mkdir -p "$home/.claude/projects" "$home/.claude/logs" "$home/.claude/autopsy" "$home/src"
    cd "$real/.claude/projects"
    # A fixed choice; none that may still grow.
    find . -mindepth 2 -maxdepth 2 -name '*.jsonl' -size -20M -mmin +600 | sort |
        shuf -n 150 --random-source=<(yes 2>/dev/null) | while read -r file; do
        mkdir -p "$home/.claude/projects/$(dirname "$file")"
        cp -p "$file" "$home/.claude/projects/$file"
        if [[ -d ${file%.jsonl} ]]; then
            cp -rp "${file%.jsonl}" "$home/.claude/projects/${file%.jsonl}"
        fi
    done
    cp -rp "$real/.claude/token-report" "$home/.claude/"
    cp -p "$real"/.claude/logs/{agent-ab*,time-cap}.jsonl "$home/.claude/logs/"
    cp -p "$real/.claude/autopsy/sessions.jsonl" "$home/.claude/autopsy/"
    cp -p "$real/.claude/history.jsonl" "$home/.claude/"
    for name in utils todo todoImplementer; do ln -s "$real/src/$name" "$home/src/$name"; done
fi
if [[ "${1:-}" == python || ! -e $work/py.sqlite ]]; then
    rm -f "$work/py.sqlite" "$work"/py.sqlite-{wal,shm}
    for _ in 1 2 3 4 5 6 7 8; do
        rc=0
        (cd "$repo" && HOME=$home PYTHONPATH=$repo/server TODOIMPL_TOKENS_DB=$work/py.sqlite \
            "$real/src/todoImplementer/.venv/bin/python" -m todoimpl.tokens.ingest --budget 45) || rc=$?
        [[ $rc == 75 ]] || break
    done
fi
rm -f "$work/dart.sqlite" "$work"/dart.sqlite-{wal,shm}
cd "$repo/packages/token_store"
HOME=$home PUB_CACHE=${PUB_CACHE:-$real/.pub-cache} TOKEN_STORE_HOME=$home \
    TOKEN_STORE_DB=$work/dart.sqlite dart test test/whole_pass_test.dart
/usr/bin/python3 tool/compare.py "$work/py.sqlite" "$work/dart.sqlite"
