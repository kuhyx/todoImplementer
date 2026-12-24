#!/bin/bash
# The memory a build needs and the memory there is, sourced by buildlock_queue.sh (wait_turn; the same rule in
# buildqueue.py, `_short`). Sets the global ROOM.

# room: set ROOM to the MB a new build may use: the PC's available memory, or what is left under a cap
# above this process (the board's slice) when that is less. Page cache and reclaimable slab count as free.
room() {
	local key value _ dir="" max now
	ROOM=0
	if [[ -n "${TODOIMPL_BUILD_ROOM_FILE:-}" ]]; then # tests pin it
		read -r ROOM <"$TODOIMPL_BUILD_ROOM_FILE" || true
		return 0
	fi
	while read -r key value _; do
		[[ "$key" == MemAvailable: ]] && ROOM=$((value / 1024)) && break
	done </proc/meminfo
	local fs="${TODOIMPL_BUILD_CGROUP_ROOT:-/sys/fs/cgroup}" # tests pin both
	while IFS= read -r dir; do [[ "$dir" == 0::* ]] && break; done <"${TODOIMPL_BUILD_CGROUP_FILE:-/proc/self/cgroup}"
	dir="${dir#0::}"
	while [[ "$dir" == /?* ]]; do
		max="" now=""
		# A capped.sh scope or slice is this call's own cap (2 GB): the build can never take more than it, so a
		# call there would wait for ever, first in line, and keep a slot empty. Shared limits still count.
		[[ "${dir##*/}" == capped-* ]] && dir="${dir%/*}" && continue
		{ read -r max <"$fs$dir/memory.max" && read -r now <"$fs$dir/memory.current"; } 2>/dev/null || true
		if [[ "$max" =~ ^[0-9]+$ && "$now" =~ ^[0-9]+$ ]]; then
			while read -r key value; do
				[[ "$key" == inactive_file || "$key" == slab_reclaimable ]] && now=$((now - value))
			done <"$fs$dir/memory.stat"
			(((max - now) / 1048576 < ROOM)) && ROOM=$(((max - now) / 1048576))
		fi
		dir="${dir%/*}"
	done
	return 0
}

# is_tests WORDS: true for a `flutter test`: flutter_parts.py runs it as 2 to 4 flutter runs of 2.5 GB each.
is_tests() {
	local words='(^|[ (/])flutter ([^)]* )?test([ )]|$)'
	[[ "$1" =~ $words ]]
}

# grown LINE: print the MB a ticket's build may still take.
grown() {
	if is_tests "$1"; then echo 8000; else echo 3000; fi
}

# The small lane: a package install or a lint needs little memory (install and `npm ci` measured under 0.3 GB,
# 2026-12-24), so it takes none of the SLOTS build slots. It has its own queue and slots, with the same memory
# check.
SMALL_SLOTS=2
SMALL_MB=2000  # MB a small job needs free
SMALL_GROWS=1500 # MB a build leaves free for a young small job
SMALL=0

# is_small TOOL ARGS...: true for `pnpm|npm|yarn [run] install|i|ci|lint|lint:*`.
is_small() {
	[[ "${1##*/}" =~ ^(pnpm|npm|yarn)$ ]] || return 1
	shift
	while [[ "${1:-}" == -* ]]; do
		case "$1" in -C | --dir | --filter | -F | --prefix) shift ;; esac
		shift || break
	done
	[[ "${1:-}" == run ]] && shift
	[[ "${1:-}" =~ ^(install|i|ci|lint|lint:[A-Za-z0-9_:-]+)$ ]]
}

# small_lane: point the queue, slot and holder names at the small lane's own.
small_lane() {
	SMALL=1 SLOTS="$SMALL_SLOTS"
	QUEUE="$HERE/small.queue" QLOCK="$HERE/small.queue.lock"
	LOCK="$HERE/small.lock" HOLDER="$HERE/small.lock.holder" SLOT_HOLDER="$HERE/small.lock.holder"
}

# ahead_grows LINE: MB a build or waiter of our own lane may still take.
ahead_grows() {
	if ((SMALL)); then echo "$SMALL_GROWS"; else grown "$1"; fi
}

# other_lane: add to wait_turn's `need` what the other lane's running jobs may still take; a small job also
# sets `busy` when a build runs, so it checks the memory then. It reads lines only and takes no flock: the
# owner's /proc entry says it is alive.
other_lane() {
	local f line dir="$HERE/small.queue"
	((SMALL)) && dir="$HERE/build.queue"
	for f in "$dir"/[0-9]*; do
		line=""
		{ read -r line <"$f"; } 2>/dev/null || continue
		[[ "${line#* }" == held\ * && -d "/proc/${line%% *}" ]] || continue
		((SMALL)) && busy=1
		[[ "${line##* since }" > "$young" ]] || continue
		if ((SMALL)); then need=$((need + $(grown "$line"))); else need=$((need + SMALL_GROWS)); fi
	done
}
