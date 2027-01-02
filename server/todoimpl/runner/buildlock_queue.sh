#!/bin/bash
# The build lock's ticket queue and the `flock` guard, sourced by buildlock.sh (protocol: buildqueue.py,
# DOCS-turns-builds.md). A waiter holds an flock on its numbered ticket while it waits and builds. A ticket whose
# flock we get is dead and removed, except a board check's (` board`, T2168) and a parked one: a card's call that
# waited CAP s exits 75, and the same command run again in the same folder takes its number back within PARK s.
# Waiters go by (rank, number), T2683: rank is the card's `priority` file (high 0, low 2, else 1), 0 once AGED.
# Needs from the wrapper: HERE QUEUE QLOCK LOCK HOLDER SLOTS RECHECK FLOCK WHAT PARK CAP DEADLINE TICKET TFD SAID
# SLOT_HOLDER CARD OWNER. Only run_locked sets DEADLINE: other callers wait as long as it takes.

HOLD=20             # s a parked place counts as ahead (9 of 10 repeats came within 10 s; buildqueue.HOLD)
SCOPE_RUN=20        # s of a time-capped scope kept for the build itself
WHY="one call waits at most that long" # why park gave up
FAR=15              # s at most between two looks of a waiter far from the front
AGED=600            # s a waiter waits, then ranks as high whatever its priority (buildqueue.AGED)
LEVEL_FILE=priority # a run dir's one-word priority (buildqueue.LEVEL_FILE)
GROWS=25            # s after its start until a build's processes say what it takes at its most (buildroom.GROWS)
ROOM=0              # MB a new build may use; room sets it
SHARE=""            # MB a build that starts beside others may take; wait_turn sets it
SHORT=""            # why a waiter with a free slot still waits; wait_turn sets it
MOST=0              # how many builds may run at once with ours and those ahead; read_most and with_most set it
CUTOFF=""           # the `since` at or before which a waiter is aged; wait_turn sets it each look
# shellcheck source-path=SCRIPTDIR source=buildlock_room.sh
source "${BASH_SOURCE[0]%/*}/buildlock_room.sh"
# shellcheck source-path=SCRIPTDIR source=buildlock_tickets.sh
source "${BASH_SOURCE[0]%/*}/buildlock_tickets.sh"
# shellcheck source-path=SCRIPTDIR source=buildlock_pool.sh
source "${BASH_SOURCE[0]%/*}/buildlock_pool.sh"

# slot_lock N: print slot N's lock file (slot 0 is build.lock, which old wrappers take).
slot_lock() {
	if (($1)); then echo "$LOCK.$1"; else echo "$LOCK"; fi
}

# limit: the flock timeout words for one wait: none with one slot (wait as long as it takes).
limit() {
	((SLOTS > 1 || CAP > 0)) && echo "-w $RECHECK"
	return 0
}

# held_by: the holder lines of the taken slots.
held_by() {
	local held="" n f
	for ((n = 0; n < SLOTS; n++)); do
		f="$(slot_lock "$n").holder"
		[[ -s "$f" ]] && held+="${held:+ + }$(<"$f")"
	done
	echo "${held:-another build}"
}

say_waiting() {
	((SAID)) && return 0
	SAID=1
	echo "waiting for build lock held by $(held_by); $1 ahead$SHORT" >&2
}

# over_cap: true once this call has waited its CAP s.
over_cap() {
	((DEADLINE && SECONDS >= DEADLINE))
}

# fit_scope: under capped.sh the wait counts against RuntimeMaxSec, so park while SCOPE_RUN s are left for the
# build instead of being killed in the queue. The cap itself is unchanged.
fit_scope() {
	local line dir="" born="" max="" word left=0 now
	if [[ -n "${TODOIMPL_BUILD_SCOPE_FILE:-}" ]]; then # tests pin it: "<started epoch> <RuntimeMaxSec>"
		read -r born max <"$TODOIMPL_BUILD_SCOPE_FILE" || true
	else
		while read -r line; do [[ "$line" == 0::* ]] && dir="${line#0::}"; done </proc/self/cgroup
		[[ "$dir" == */capped-*.scope ]] || return 0
		while read -r line; do
			if [[ "$line" == RuntimeMaxSec=* ]]; then max="${line#*=}"; fi
		done 2>/dev/null <"${XDG_RUNTIME_DIR:-/run/user/$UID}/systemd/transient/${dir##*/}" || return 0
		born="$(stat -c %Y "/sys/fs/cgroup$dir" 2>/dev/null)" || return 0
	fi
	for word in $max; do
		case "$word" in
		*h) left=$((left + ${word%h} * 3600)) ;;
		*min) left=$((left + ${word%min} * 60)) ;;
		*s) left=$((left + ${word%[.s]*})) ;;
		*) return 0 ;;
		esac
	done
	((left)) || return 0
	printf -v now '%(%s)T' -1
	left=$((born + left - now - SCOPE_RUN))
	((left < CAP)) || return 0
	DEADLINE=$((SECONDS + (left > 0 ? left : 0)))
	((DEADLINE)) || DEADLINE=-1 # 0 means no deadline
	WHY="this job's time cap ends soon"
}

# park: this call has waited its CAP s: say the place and who holds the slots, park the ticket, exit 75.
park() {
	local f n=0 line=""
	for f in "$QUEUE"/[0-9]*; do [[ -e "$f" ]] && n=$((n + 1)); done
	read -r line <"$TICKET" || true
	printf '%s %s\n' "$$" "$PWD" >"$(side "$TICKET")"
	write_ticket "$TICKET" parked "${line##* since }" # the wait start stays: aging counts on (T2683)
	exec {TFD}>&-
	exec 9>&-
	echo "buildlock: queued: position $((AHEAD + 1)) of $n, held by $(held_by); run the same command again within" \
		"$PARK s to keep your place (waited $SECONDS s: $WHY)$SHORT" >&2
	exit 75
}

# take_slot: lock a free slot on fd 9, set SLOT_HOLDER; all busy (an old wrapper, a hand-held lock):
# wait on slot 0, looking again every RECHECK s when there is more than one slot.
take_slot() {
	local n lock
	while :; do
		for ((n = 0; n < SLOTS; n++)); do
			lock="$(slot_lock "$n")"
			exec 9>>"$lock"
			if "$FLOCK" -n 9; then
				SLOT_HOLDER="$lock.holder"
				return 0
			fi
			exec 9>&-
		done
		over_cap && park
		say_waiting 0
		exec 9>>"$LOCK"
		# shellcheck disable=SC2046 # limit prints flock words
		if "$FLOCK" $(limit) 9; then
			SLOT_HOLDER="$HOLDER"
			return 0
		fi
		exec 9>&-
	done
}

# whose: set CARD (the ticket's) and OWNER (the holder line's). Without TODOIMPL_BUILD_CARD a board run dir under
# HERE names the card, else the git repo names the holder line only: the ticket's card is read as an id (T2516).
whose() {
	CARD="${TODOIMPL_BUILD_CARD:-}" OWNER=""
	local dir root rel
	dir="$(pwd -P 2>/dev/null)" || dir="$PWD"
	root="$(cd -P -- "${HERE:?}" && pwd)"
	if [[ -z "$CARD" && "$dir/" == "$root"/?*/* ]]; then
		rel="${dir#"$root"/}"
		[[ "$rel" == */children/?* ]] && rel="${rel#*/children/}"
		CARD="${rel%%/*}"
	fi
	while [[ -z "$CARD" && "$dir" == /?* && "$dir" != "${HOME:-}" ]]; do
		if [[ -e "$dir/.git" ]]; then
			[[ "$dir" == */.claude/worktrees/* ]] && dir="${dir%%/.claude/worktrees/*}"
			OWNER="${dir##*/}"
			break
		fi
		dir="${dir%/*}"
	done
	CARD="${CARD:-?}" OWNER="${OWNER:-${CARD:-?}}"
}

# card_rank LINE: set RANK from a ticket line: 0 when its `since` is CUTOFF or older, else its card's level
# from `<card>/priority` under HERE (a child's under `<id8>-0/children`): high 0, low 2, anything else 1.
card_rank() {
	local rest card since word="" f
	rest="${1#* }" && rest="${rest#* }" && card="${rest%% *}"
	since="${1##* since }" && since="${since% board}"
	if [[ "$since" == [0-9]* && ! "$since" > "$CUTOFF" ]]; then
		RANK=0
		return 0
	fi
	if [[ "$card" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]]; then
		for f in "$HERE/$card/$LEVEL_FILE" "$HERE/${card%%-*}-0/children/$card/$LEVEL_FILE"; do
			[[ -f "$f" ]] || continue
			read -r word _ <"$f" 2>/dev/null || true
			break
		done
	fi
	case "$word" in high) RANK=0 ;; low) RANK=2 ;; *) RANK=1 ;; esac
}

# went_before RANK: our build starts now: each place away for HOLD s or more that we (of RANK) pass gets a `since`
# old enough to rank as high, so its card has the next free slot. Its mtime (when it was parked) stays.
went_before() {
	local me="$1" f fd line at
	for f in "$QUEUE"/[0-9]*; do
		line=""
		{ read -r line <"$f"; } 2>/dev/null || continue
		[[ "${line#* }" == parked\ * ]] || continue
		card_rank "$line"
		((RANK < me)) || { ((RANK == me)) && [[ "${f##*/}" < "${TICKET##*/}" ]]; } || continue
		{ exec {fd}<"$f"; } 2>/dev/null || continue
		if "$FLOCK" -w 1 "$fd" && [[ "$f" -ef "/proc/$$/fd/$fd" ]] && read -r line <&"$fd" &&
			parked_ticket "$f" "$line" && ! parked_ticket "$f" "$line" "$HOLD" &&
			[[ "${line##* since }" > "$CUTOFF" ]]; then
			at="$(stat -c %y "$f")"
			printf '%s since %s\n' "${line% since *}" "$CUTOFF" >"$f"
			touch -d "$at" "$f"
		fi
		exec {fd}<&-
	done
}

# wait_turn: wait until fewer than SLOTS tickets go before ours: every live held one, and every live waiter or
# fresh parked place with a lower (rank, number). It blocks on a held ticket, else on the last waiter ahead for
# RECHECK s, and counts again (T2420); with 2*SLOTS or more ahead it blocks on that waiter, up to FAR s the
# further back it stands. With another live build before it, it also waits until ROOM holds its
# need plus what the builds ahead may still take (ahead_grows); the only live build always goes, so nothing starves.
# What is left then is its SHARE: a test in parts starts no more parts than that holds. A build that needs every CPU
# (whole) goes with no other: it waits for those before it, and those behind wait for it, also while it waits.
# So does one that has no time for company, or that finds the PC full (MOST, company.py). One session's memory: pass_short.
wait_turn() {
	local mine="${TICKET##*/}" f n prev held fd ahead line me now words skip=" " busy need young own full wait
	local -a before
	while :; do
		printf -v now '%(%s)T' -1
		printf -v CUTOFF '%(%F %T)T' "$((now - AGED))"
		printf -v young '%(%F %T)T' "$((now - GROWS))"
		line=""
		read -r line <"$TICKET" || true
		busy=0 need=3000 SHORT="" full=0
		whole "$line" && full=1
		read_most
		with_most "$mine:${line%% *}"
		is_tests "$WHAT" && need=5000
		((SMALL)) && need=$SMALL_MB
		own="$need" SHARE=""
		card_rank "$line"
		me="$RANK"
		prev="" held="" ahead=0 before=()
		MTIMES=()
		for f in "$QUEUE"/[0-9]*; do
			n="${f##*/}"
			[[ -e "$f" && "$n" != "$mine" && "$skip" != *" $n "* ]] || continue
			{ exec {fd}<"$f"; } 2>/dev/null || continue
			line=""
			read -r line <&"$fd" || true
			if [[ "${line#* }" == parked\ * ]]; then # judged by its line: another waiter's probe may hold its flock
				parked_mtimes
				if parked_ticket "$f" "$line"; then
					card_rank "$line" # a parked place counts for HOLD s: then it keeps only its number
					parked_ticket "$f" "$line" "$HOLD" &&
						{ ((RANK < me)) || { ((RANK == me)) && [[ "$n" < "$mine" ]]; }; } && ahead=$((ahead + 1))
				elif "$FLOCK" -n "$fd"; then
					rm -f "$f"
				fi
			elif ! owned "$f" "$line" && "$FLOCK" -n "$fd"; then
				read -r line <"$f" || true # it may have parked since we read it
				if [[ "$line" == *" board" ]]; then
					skip+="$n "
				elif [[ "${line#* }" != parked\ * ]]; then
					rm -f "$f"
				fi
			elif [[ "${line#* }" == held\ * ]]; then
				held="$f" ahead=$((ahead + 1)) busy=1
				before+=("$n $line")
			else
				card_rank "$line"
				if ((RANK < me)) || { ((RANK == me)) && [[ "$n" < "$mine" ]]; }; then
					prev="$f" ahead=$((ahead + 1)) busy=1
					before+=("$n $line")
				fi
			fi
			exec {fd}<&-
		done
		((SMALL)) || pass_short
		AHEAD="$ahead"
		MTIMES=()
		if ((ahead < SLOTS)); then
			# only here does it matter what those ahead take, and asking costs processes
			for line in "${before[@]}"; do
				n="${line%% *}" line="${line#* }"
				whole "$line" && full=1
				with_most "$n:${line%% *}"
				need=$((need + $(ahead_grows "$line")))
			done
			other_lane
			((busy)) || break
			if ((full)); then
				SHORT="; a slot is free but a C++ build needs every CPU: it runs with no other build"
			elif ((!SMALL)) && pool_of "$$" "($WHAT)" && POOL_COUNTS="held wait" pool_short "$POOL" "($WHAT)" "${before[@]}"; then
				SHORT="; a slot is free but this session's memory is short: $POOL_LEFT MB left, $POOL_NEED MB needed"
			elif ((ahead >= MOST)); then
				SHORT="; a slot is free but the PC is full or a build has no time to share it: $MOST at once now"
			else
				room
				SHARE=$((ROOM - need + own))
				((ROOM < need)) || break
				SHORT="; a slot is free but memory is short: $ROOM MB left, $need MB needed"
			fi
		fi
		over_cap && park
		words="-w $RECHECK"
		if ((ahead >= 2 * SLOTS)) && [[ -n "$prev" ]]; then # far from the front: look less often, up to FAR s
			wait=$((RECHECK + (ahead - 2 * SLOTS) / 2))
			((wait < FAR)) || wait=$FAR
			((DEADLINE <= 0 || wait <= DEADLINE - SECONDS)) || wait=$((DEADLINE - SECONDS)) # exit 75 stays on time
			words="-w $((wait > 1 ? wait : 1))"
		elif [[ -n "$held" ]]; then
			prev="$held"
			((SLOTS > 1 || CAP > 0)) || words="" # as `limit`, without its subshell
		fi
		[[ -n "$prev" ]] || { sleep 1 && continue; } # only parked places ahead: nothing to block on
		{ exec {fd}<"$prev"; } 2>/dev/null || continue
		say_waiting "$ahead"
		# shellcheck disable=SC2086 # words are flock options
		"$FLOCK" $words "$fd" && skip=" "
		exec {fd}<&-
	done
	went_before "$me"
}

drop_ticket() {
	keep_place
	rm -f "$TICKET" "$(side "$TICKET")"
	exec {TFD}>&-
}

# live_ticket: true when any ticket's owner is alive (waiting or building).
live_ticket() {
	local f fd line
	for f in "$QUEUE"/[0-9]*; do
		[[ -e "$f" ]] || continue
		{ exec {fd}<"$f"; } 2>/dev/null || continue
		line=""
		read -r line <&"$fd" || true # a parked place is nobody's live ticket, locked or not
		if [[ "${line#* }" != parked\ * ]] && ! "$FLOCK" -n "$fd"; then
			exec {fd}<&-
			return 0
		fi
		exec {fd}<&-
	done
	return 1
}

show_queue() {
	local f fd n=0 line pid rest
	for f in "$QUEUE"/[0-9]*; do
		[[ -e "$f" ]] || continue
		{ exec {fd}<"$f"; } 2>/dev/null || continue
		line=""
		read -r line <&"$fd" || true
		if [[ "${line#* }" == parked\ * ]]; then
			parked_ticket "$f" "$line" || ! "$FLOCK" -n "$fd" || rm -f "$f"
		elif "$FLOCK" -n "$fd"; then
			read -r line <"$f" || true
			[[ "$line" == *" board" || "${line#* }" == parked\ * ]] || rm -f "$f"
		else
			read -r line <"$f" || true
			n=$((n + 1))
			read -r pid rest <<<"$line" || true
			echo "${1:-}$n ${rest:-wait ? () since ?} pid ${pid:-0}"
		fi
		exec {fd}<&-
	done
}

# guard_flock ARGS...: the `flock` shim (T2167). A blocking flock on build.lock waits its turn like any build, a
# `-n` one fails while anyone is queued, one on the holder or queue files is refused.
guard_flock() {
	[[ "${TODOIMPL_BUILD_LOCK_HELD:-}" == 1 ]] && exec "$FLOCK" "$@"
	local word target lock=0 nonblock=0 rc=0
	for word in "$@"; do
		[[ "$word" == -u || "$word" == --unlock ]] && exec "$FLOCK" "$@"
		[[ "$word" == --nonblock || ("$word" == -[!-]* && "$word" == *n*) ]] && nonblock=1
		target="$word"
		[[ "$word" =~ ^[0-9]+$ ]] && target="/proc/$$/fd/$word"
		[[ -e "$target" ]] && target="$(realpath -- "$target")" || target="$(realpath -m -- "$target")"
		case "$target" in
		"$(realpath -m -- "$LOCK")" | "$(realpath -m -- "$LOCK")".[0-9]) lock=1 ;;
		"$(realpath -m -- "$HOLDER")"* | "$(realpath -m -- "$QUEUE")"* | "$(realpath -m -- "$LOCK")".*.holder*)
			echo "buildlock: refusing flock on the build lock's holder or queue files: run each heavy command" \
				"plainly (the shims queue it) or as buildlock.sh <tool> [args...]; see the queue with" \
				"buildlock.sh --queue" >&2
			exit 2
			;;
		esac
	done
	((lock)) || exec "$FLOCK" "$@"
	if ((nonblock)); then
		live_ticket && exit 1
		exec "$FLOCK" "$@"
	fi
	WHAT="flock $*"
	take_ticket
	wait_turn
	"$FLOCK" "$@" {TFD}>&- || rc=$?
	drop_ticket
	exit "$rc"
}
