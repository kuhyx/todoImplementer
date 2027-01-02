#!/bin/bash
# The tests of every repo, for nolimit-nightly.service: the Dart program when it is built
# (scripts/build_packages.sh), else the Python one. The way back to Python:
#   mkdir -p ~/.config/todoimplementer && touch ~/.config/todoimplementer/python_side
# A repo as an argument is tested now, also when it is fresh.
set -euo pipefail

REPO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
readonly REPO
readonly PROGRAM="${TODOIMPL_PACKAGES:-$HOME/.local/lib/todoimplementer}/board/bundle/bin/nolimit_nightly"
readonly SIDE="${TODOIMPL_SIDE_FILE:-$HOME/.config/todoimplementer/python_side}"

if [[ ! -e "$SIDE" && -x "$PROGRAM" ]]; then
	exec "$PROGRAM" "$@"
fi
echo "nolimit_nightly: the Python version" >&2
export PYTHONPATH="$REPO/server"
exec uv run --frozen --project "$REPO" python -m todoimpl.nolimit.nightly "$@"
