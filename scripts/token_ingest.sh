#!/bin/bash
# One pass over the transcripts, for token-ingest.service: the Dart program when it is built
# (scripts/build_packages.sh), else the Python one. The way back to Python:
#   mkdir -p ~/.config/todoimplementer && touch ~/.config/todoimplementer/python_side
# Arguments go to the program; exit 75 = more is left to read, the next call goes on.
set -euo pipefail

REPO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
readonly REPO
readonly PROGRAM="${TODOIMPL_PACKAGES:-$HOME/.local/lib/todoimplementer}/token_store/bundle/bin/token_ingest"
readonly SIDE="${TODOIMPL_SIDE_FILE:-$HOME/.config/todoimplementer/python_side}"

if [[ ! -e "$SIDE" && -x "$PROGRAM" ]]; then
	exec "$PROGRAM" --prices "$REPO/server/todoimpl/tokens/prices.json" "$@"
fi
echo "token_ingest: the Python version" >&2
export PYTHONPATH="$REPO/server"
exec uv run --frozen --project "$REPO" python -m todoimpl.tokens.ingest "$@"
