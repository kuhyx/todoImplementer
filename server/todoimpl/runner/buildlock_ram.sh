#!/bin/bash
# A temp folder in RAM for one `flutter test`; sourced by buildlock.sh. Bash only.

readonly RAM="${TODOIMPL_BUILD_RAM-/dev/shm}" # tests pin it; empty: never
readonly RAM_ROOM=6000 # MB of memory that must be free: a run keeps up to 0.8 GB there, and seven may go at once
readonly RAM_FREE=2000 # MB that must be free in the RAM disk itself
RAM_DIR=""

# ram_tmp: point TMPDIR of a `flutter test` at a new folder in RAM. With one compile per test file flutter writes
# about 154 MB per file there and deletes it when that file is done: 91 files wrote 14 to 17 GB to the drive in
# 25 s. After some such runs the drive did 50 MB/s, and every build on the PC waited for it (d2c43923). Eight files
# wrote 1,229 MB before and 121 MB now, with at most 491 MB in RAM. In a capped.sh scope (2 GB) or with little free
# memory the run keeps the TMPDIR it has. The folder's name has this process's number, which the tool keeps after an
# `exec`: disktmp.sweep_ram removes the folder of a killed run.
ram_tmp() {
	[[ -n "$RAM" && -d "$RAM" && -w "$RAM" ]] || return 0
	[[ "$(</proc/self/cgroup)" != */capped-* ]] || return 0
	room
	((ROOM >= RAM_ROOM)) || return 0
	local blocks size
	read -r blocks size < <(stat -f -c '%a %S' "$RAM" 2>/dev/null) || return 0
	((blocks * size / 1048576 >= RAM_FREE)) || return 0
	RAM_DIR="$(mktemp -d "$RAM/todoimpl-test.$$.XXXXXX" 2>/dev/null)" || return 0
	export TMPDIR="$RAM_DIR"
}

# drop_ram: remove that folder once the tool has ended.
drop_ram() {
	[[ -z "$RAM_DIR" ]] || rm -rf -- "${RAM_DIR:?}" || true
}
