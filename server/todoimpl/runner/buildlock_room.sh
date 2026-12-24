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
