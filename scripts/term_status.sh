#!/bin/bash
# The status hook of ~/.claude/settings.json: the Dart program when it is built (scripts/build_packages.sh),
# else the Python one. It reads the event on stdin. A status hook never breaks a session: the exit code is 0.
# The way back to Python: mkdir -p ~/.config/todoimplementer && touch ~/.config/todoimplementer/python_side
[[ -n "${TODOIMPL_RUN_DIR:-}" ]] || exit 0
program="${TODOIMPL_PACKAGES:-$HOME/.local/lib/todoimplementer}/run_hooks/bundle/bin/run_hook"
if [[ -x "$program" && ! -e "${TODOIMPL_SIDE_FILE:-$HOME/.config/todoimplementer/python_side}" ]]; then
	exec "$program" ti_status
fi
exec /usr/bin/python3 -S -s "${BASH_SOURCE[0]%/*}/../server/todoimpl/term/hooks/ti_status.py"
