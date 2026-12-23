#!/bin/bash
# systemd-run shim for board sessions (T2401, cardslice.py): a job a session starts in the shared board slice
# (`--slice=todoimpl.slice`) joins its own card's slice (`$TODOIMPL_SLICE`) instead, so one card's job is
# capped on its own and can never throttle every other card. Anything else passes through untouched: a unit
# with no slice may be a real service a deploy starts, which a card's Cancel must not stop.
set -euo pipefail

readonly PARENT=todoimpl.slice

# find_real: the first systemd-run on PATH that is not a board shim.
find_real() {
	local dir
	local -a dirs
	IFS=: read -ra dirs <<<"${PATH:-}"
	for dir in "${dirs[@]}"; do
		[[ -n "$dir" && -x "$dir/systemd-run" && ! -d "$dir/systemd-run" ]] || continue
		[[ "$dir/systemd-run" -ef "$0" || -e "$dir/../buildlock.sh" ]] && continue
		echo "$dir/systemd-run"
		return 0
	done
	return 1
}

real="$(find_real)" || {
	echo "systemd-run: not found on PATH" >&2
	exit 127
}
slice="${TODOIMPL_SLICE:-}"
args=()
prev=""
opts=1
placed=0 # a --slice was named: the caller chose where the unit runs
scope=0
for arg in "$@"; do
	if [[ -n "$slice" && "$opts" == 1 ]]; then
		if [[ "$arg" == "--slice=$PARENT" ]]; then
			arg="--slice=$slice"
		elif [[ "$prev" == --slice && "$arg" == "$PARENT" ]]; then
			arg="$slice"
		fi
		[[ "$arg" == --slice=* || "$prev" == --slice ]] && placed=1
		[[ "$arg" == --scope ]] && scope=1
		[[ "$arg" == -- ]] && opts=0
	fi
	args+=("$arg")
	prev="$arg"
done
# A session's unit with no slice (an emulator, a dev server, a full test run) would run uncapped in app.slice
# (2026-12-04: that ran the desktop out of RAM/CPU). It joins the shared capped side slice
# (deploy/todoimpl-side.slice; not a card slice, so a card's Cancel still leaves it alone), at the board's
# low weight and nice 10. A caller's own -p comes later on the line and wins. systemd refuses Nice for a --scope
# ("Unknown assignment: Nice=10"); a scope's command is a child of this process, so it gets nice 10 from here.
readonly SIDE=todoimpl-side.slice
low=()
if [[ -n "$slice" && "$placed" == 0 ]]; then
	low=(--slice="$SIDE" -p CPUWeight=20 -p IOWeight=20)
	if ((!scope)); then
		low+=(-p Nice=10)
	elif (($(nice) < 10)); then
		renice -n 10 -p $$ >/dev/null
	fi
fi
exec "$real" "${low[@]}" "${args[@]}"
