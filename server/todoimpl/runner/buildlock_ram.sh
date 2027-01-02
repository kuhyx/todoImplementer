#!/bin/bash
# A temp folder in RAM for one `flutter test`; sourced by buildlock.sh. Bash only.

readonly RAM="${TODOIMPL_BUILD_RAM-/dev/shm}" # tests pin it; empty: never
readonly RAM_ROOM=6000 # MB of memory that must be free: a run keeps up to 0.8 GB there, and seven may go at once
readonly RAM_FREE=2000 # MB that must be free in the RAM disk itself
# MB a run in a capped.sh scope may take. What it keeps in RAM counts for the scope (2 GB, with no swap), and a run that
# goes over is killed. Measured on kartka (58,000 lines) and tunedeck: one file 1.6 GB and 0.2 GB in RAM, many files two
# at a time 1.4 GB and 0.3 GB, four at a time 1.8 GB and 0.3 GB.
readonly RAM_CAPPED=1900 RAM_CAPPED_WIDE=2600
RAM_DIR="" RAM_JOBS="" # RAM_JOBS: the width the run has to take for its place in RAM; empty: any

# scope_room: set SCOPE_ROOM to the MB left in the capped.sh scope this runs in, and in its session's slice, whichever
# is less; empty outside one. Files the kernel can drop count as free.
scope_room() {
	local key value _ dir="" max now left
	SCOPE_ROOM=""
	local fs="${TODOIMPL_BUILD_CGROUP_ROOT:-/sys/fs/cgroup}" # tests pin both
	while IFS= read -r dir; do [[ "$dir" == 0::* ]] && break; done <"${TODOIMPL_BUILD_CGROUP_FILE:-/proc/self/cgroup}"
	dir="${dir#0::}"
	while [[ "$dir" == /?* ]]; do
		if [[ "${dir##*/}" == capped-* ]]; then
			max=0 now=0 # no answer: as if full
			{
				read -r max <"$fs$dir/memory.max"
				while read -r key value; do
					[[ "$key" =~ ^(anon|shmem|slab_unreclaimable)$ ]] && now=$((now + value))
				done <"$fs$dir/memory.stat"
			} 2>/dev/null || true
			if [[ "$max" =~ ^[0-9]+$ ]]; then
				left=$(((max - now) / 1048576))
				[[ -n "$SCOPE_ROOM" ]] && ((SCOPE_ROOM <= left)) || SCOPE_ROOM="$left"
			fi
		fi
		dir="${dir%/*}"
	done
	return 0
}

# ram_tmp FILES WIDE: point TMPDIR of a `flutter test` at a new folder in RAM. With one compile per test file flutter
# writes about 154 MB per file there and deletes it when that file is done: 91 files wrote 14 to 17 GB to the drive in
# 25 s. After some such runs the drive did 50 MB/s, and every build on the PC waited for it (d2c43923). Eight files
# wrote 1,229 MB before and 121 MB now, with at most 491 MB in RAM. With little free memory the run keeps the TMPDIR it
# has. The folder's name has this process's number, which the tool keeps after an `exec`: disktmp.sweep_ram removes the
# folder of a killed run.
# FILES: the test files the call names; WIDE: 1 when it sets a width itself. In a capped.sh scope such runs wrote 1.1 TB
# in a day, and the SSD slowed itself down from the heat (2027-01-02). One file fits there; many fit two at a time
# (RAM_JOBS), which took 51 s for 34 files against 50 s with four, as the scope has 2.4 CPUs.
ram_tmp() {
	[[ -n "$RAM" && -d "$RAM" && -w "$RAM" ]] || return 0
	local jobs=""
	scope_room
	if [[ -n "$SCOPE_ROOM" ]]; then
		((SCOPE_ROOM >= RAM_CAPPED)) || return 0
		if (($1 != 1 && SCOPE_ROOM < RAM_CAPPED_WIDE)); then
			(($2)) && return 0
			jobs=2
		fi
	fi
	room
	((ROOM >= RAM_ROOM)) || return 0
	local blocks size
	read -r blocks size < <(stat -f -c '%a %S' "$RAM" 2>/dev/null) || return 0
	((blocks * size / 1048576 >= RAM_FREE)) || return 0
	RAM_DIR="$(mktemp -d "$RAM/todoimpl-test.$$.XXXXXX" 2>/dev/null)" || return 0
	RAM_JOBS="$jobs"
	export TMPDIR="$RAM_DIR"
}

# drop_ram: remove that folder once the tool has ended.
drop_ram() {
	[[ -z "$RAM_DIR" ]] || rm -rf -- "${RAM_DIR:?}" || true
}
