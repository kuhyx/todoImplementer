#!/bin/bash
# The token audit: the Dart program when it is built (scripts/build_packages.sh), else the Python one.
# The way back to Python: mkdir -p ~/.config/todoimplementer && touch ~/.config/todoimplementer/python_side
#   token_audit.sh [--recommend] [--json] [--since S] [--until S] [--no-write]   the report
#   token_audit.sh checkup [TURNS] [TOTAL]   the size of what each call carries
#   token_audit.sh ledger JSON               notes an applied lever
#   token_audit.sh surfaces                  JSON: surface -> tokens
#   token_audit.sh notes                     the cost of each todo note
# Start it with ~/.claude/scripts/capped.sh in front. A first run has gigabytes to read: it stops in time, keeps
# what it read and exits with 75; the same command run again reads on from there.
set -euo pipefail

REPO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
readonly REPO
readonly PROGRAM="${TODOIMPL_PACKAGES:-$HOME/.local/lib/todoimplementer}/token_store/bundle/bin/token_audit"
readonly SIDE="${TODOIMPL_SIDE_FILE:-$HOME/.config/todoimplementer/python_side}"

if [[ ! -e "$SIDE" && -x "$PROGRAM" ]]; then
	exec "$PROGRAM" --prices "$REPO/server/todoimpl/tokens/prices.json" "$@"
fi
echo "token_audit: the Python version" >&2
export PYTHONPATH="$REPO/server"
case "${1:-}" in
checkup | notes) exec python3 -m "todoimpl.tokens.audit.$1" "${@:2}" ;;
ledger) exec python3 -c 'import json, sys
from todoimpl.tokens.audit import history
history.append_ledger(json.loads(sys.argv[1]))' "${@:2}" ;;
surfaces) exec python3 -c 'import json
from todoimpl.tokens.audit import surfaces
print(json.dumps({one.name: one.est_tokens for one in surfaces.collect()}))' ;;
*) exec python3 -m todoimpl.tokens.audit "$@" ;;
esac
