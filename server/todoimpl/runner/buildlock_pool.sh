#!/bin/bash
# The memory one session's builds share, sourced by buildlock_queue.sh (wait_turn). Starts no process.
#
# kuhy's capped.sh puts all that one session runs in one slice, capped-<session>.slice, of 4 GB with no swap. The
# queue saw only the PC's memory and let three builds of one session in there. At its limit the kernel drops the
# pages of files and reads them back: on 2027-01-01 it looked at 6.8 million pages a second, read 18,000 times a
# second from the disk and killed 196 processes in 5 h, and each build on the PC waited for that disk (d2c43923-1).
# So a build joins another one of its session only while the slice has room for both, and one that waits for its
# own session keeps nobody else back.

PROCS="${TODOIMPL_BUILD_PROC:-/proc}" # tests pin it
POOL_MB=1600      # MB one build takes: a compiler of up to 1200, a tester of 300 and the tool of 90 (the kills' lists)
POOL_FLUTTER=2500 # MB a flutter one takes: compilers of 1000 and 430, a tester of 570, the tool (replay, 2027-01-02)
POOL_COUNTS=held # the states of the tickets that count
POOL="" POOL_LEFT=0 POOL_NEED=0 POOL_MOST=0

# pool_of PID LINE: set POOL to the session slice the build of ticket LINE runs in, "" for none. A `capped.sh`
# call waits outside the slice it will use: its session says which.
pool_of() {
	local group="" word inside='^0::(.*/capped-[A-Za-z0-9]+\.slice)(/|$)' user='^0::(.*/user@[0-9]+\.service)/'
	local -a words=()
	POOL=""
	[[ -z "${TODOIMPL_BUILD_ROOM_FILE:-}" || -n "${TODOIMPL_BUILD_PROC:-}" ]] || return 0 # tests pin the memory
	{ while IFS= read -r group; do [[ "$group" == 0::* ]] && break; done <"$PROCS/$1/cgroup"; } 2>/dev/null || return 0
	[[ "$group" =~ $inside ]] && POOL="${BASH_REMATCH[1]}" && return 0
	[[ "$2" == *"(capped.sh "* && "$group" =~ $user ]] || return 0
	group="${BASH_REMATCH[1]}"
	{ mapfile -d '' -t words <"$PROCS/$1/environ"; } 2>/dev/null || return 0
	for word in "${words[@]}"; do
		[[ "$word" == CLAUDE_CODE_SESSION_ID=?* ]] || continue
		word="${word#*=}"
		POOL="$group/capped.slice/capped-${word//[^A-Za-z0-9]/}.slice"
	done
	return 0
}

# pool_most WORDS: set POOL_MOST to the MB the build of a ticket line or "(command)" takes at its most.
pool_most() {
	local tool='(^|[ (/])flutter '
	POOL_MOST=$POOL_MB
	[[ ! "$1" =~ $tool ]] || POOL_MOST=$POOL_FLUTTER
}

# pool_short POOL WORDS TICKET...: true when the builds among the TICKETs ("number line") that run in POOL leave
# too little of it for the one of WORDS. False when none runs there: the only build of a session always goes.
# With POOL_COUNTS="held wait" a build that waits before ours counts as one that runs: two that saw the same build
# end both started, and the kernel stopped one (replay, 2027-01-02).
pool_short() {
	local pool="$1" line state max="" now="" key value _ running=0
	local fs="${TODOIMPL_BUILD_CGROUP_ROOT:-/sys/fs/cgroup}"
	pool_most "$2"
	POOL_NEED=$POOL_MOST
	shift 2
	[[ -n "$pool" ]] || return 1
	for line in "$@"; do
		line="${line#* }"
		state="${line#* }"
		[[ " $POOL_COUNTS " == *" ${state%% *} "* ]] || continue
		pool_of "${line%% *}" "$line"
		[[ "$POOL" == "$pool" ]] || continue
		running=1
		took "${line%% *}"
		pool_most "$line"
		((TOOK >= POOL_MOST)) || POOL_NEED=$((POOL_NEED + POOL_MOST - TOOK))
	done
	((running)) || return 1
	{ read -r max <"$fs$pool/memory.max" && read -r now <"$fs$pool/memory.current"; } 2>/dev/null || return 1
	[[ "$max" =~ ^[0-9]+$ && "$now" =~ ^[0-9]+$ ]] || return 1
	while read -r key value _; do
		[[ "$key" == inactive_file || "$key" == slab_reclaimable ]] && now=$((now - value))
	done <"$fs$pool/memory.stat"
	POOL_LEFT=$(((max - now) / 1048576))
	((POOL_LEFT < POOL_NEED))
}

# pass_short: take the waiters whose own session is full out of `before` and `ahead` of wait_turn.
pass_short() {
	local line ticket pool key
	local -a all=("${before[@]}")
	local -A full_pools=()
	before=()
	for line in "${all[@]}"; do
		if [[ "${line#* * }" != held\ * ]]; then
			ticket="${line#* }"
			pool_of "${ticket%% *}" "$ticket"
			pool="$POOL"
			if [[ -n "$pool" ]]; then
				pool_most "$ticket"
				key="$pool $POOL_MOST"
				[[ -n "${full_pools[$key]:-}" ]] ||
					if pool_short "$pool" "$ticket" "${all[@]}"; then full_pools[$key]=yes; else full_pools[$key]=no; fi
				[[ "${full_pools[$key]}" == yes ]] && ahead=$((ahead - 1)) && continue
			fi
		fi
		before+=("$line")
	done
}
