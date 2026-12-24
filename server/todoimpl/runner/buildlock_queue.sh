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
AGED=600            # s a waiter waits, then ranks as high whatever its priority (buildqueue.AGED)
LEVEL_FILE=priority # a run dir's one-word priority (buildqueue.LEVEL_FILE)
GROWS=25            # s after its start in which a build may still grow to its full memory (buildqueue.GROWS)
ROOM=0              # MB a new build may use; room sets it
SHORT=""            # why a waiter with a free slot still waits; wait_turn sets it
CUTOFF=""           # the `since` at or before which a waiter is aged; wait_turn sets it each look
# shellcheck source-path=SCRIPTDIR source=buildlock_room.sh
source "${BASH_SOURCE[0]%/*}/buildlock_room.sh"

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

# parked_ticket FILE LINE [S]: true when LINE (FILE's, whose flock we hold) was parked less than S (PARK) s ago.
parked_ticket() {
	local now
	[[ "${2#* }" == parked\ * ]] || return 1
	printf -v now '%(%s)T' -1
	((now - $(stat -c %Y "$1" 2>/dev/null || echo 0) < ${3:-$PARK}))
}

# side FILE: the file naming the folder a parked ticket came from ("pid folder"; a stale one has another pid).
side() {
	echo "$QUEUE/.dir.${1##*/}"
}

# other_folder FILE LINE: true when FILE's ticket was parked in another folder than this one: the same command
# there is another agent's call. An old wrapper left no folder: its place stays claimable.
other_folder() {
	local pid="" dir=""
	{ read -r pid dir <"$(side "$1")"; } 2>/dev/null || return 1
	[[ "$pid" == "${2%% *}" && "$dir" != "$PWD" ]]
}

# claim_parked: take back the ticket this same command (and card) parked, if it is still there; sets TICKET, TFD.
claim_parked() {
	local f fd line
	for f in "$QUEUE"/[0-9]*; do
		[[ -e "$f" ]] || continue
		{ exec {fd}<>"$f"; } 2>/dev/null || continue
		line=""
		read -r line <&"$fd" || true
		# -w: a waiter that looks at the place holds its flock for a moment; giving up then would lose the place
		if [[ "${line#* }" == "parked $CARD (${WHAT:0:120}) since "* ]] && ! other_folder "$f" "$line" &&
			"$FLOCK" -w 2 "$fd" && [[ "$f" -ef "/proc/$$/fd/$fd" ]]; then
			read -r line <"$f" || true # a build may have passed it meanwhile (went_before)
			if parked_ticket "$f" "$line"; then
				TICKET="$f" TFD="$fd"
				write_ticket "$f" wait "${line##* since }" # it keeps its wait start: aging counts on
				return 0
			fi
		fi
		exec {fd}<&-
	done
	return 1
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

# write_ticket PATH STATE [SINCE]: what `--queue` and the hold ceiling read; rewritten in place, never replaced,
# because the owner's flock is on this inode. CARD may be unset: a wrapper older than this lib (T2516).
write_ticket() {
	local now="${3:-}"
	[[ "$now" == [0-9]* ]] || printf -v now '%(%F %T)T' -1
	printf '%s %s %s (%s) since %s\n' "$$" "$2" "${CARD:-${TODOIMPL_BUILD_CARD:-?}}" "${WHAT:0:120}" "$now" >"$1"
}

# take_ticket [claim]: join the queue under the queue lock with the next number; stale temp files go first.
# `claim`: first take back this command's own parked place (a repeat after exit 75).
take_ticket() {
	local qfd f last=0
	mkdir -p "$QUEUE"
	exec {qfd}>>"$QLOCK"
	"$FLOCK" "$qfd"
	rm -f "$QUEUE"/.new.*
	if [[ "${1:-}" == claim ]] && claim_parked; then
		exec {qfd}>&-
		return 0
	fi
	for f in "$QUEUE"/[0-9]*; do [[ -e "$f" ]] && last="${f##*/}"; done
	printf -v TICKET '%s/%012d' "$QUEUE" "$((10#$last + 1))"
	exec {TFD}>"$QUEUE/.new.$$"
	"$FLOCK" "$TFD"
	write_ticket "$QUEUE/.new.$$" wait
	mv -f "$QUEUE/.new.$$" "$TICKET"
	exec {qfd}>&-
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
# RECHECK s, and counts again (T2420). With another live build before it, it also waits until ROOM holds its
# need plus what the builds ahead may still take (waiters, and builds younger than GROWS s); the only live build
# always goes, so nothing starves.
wait_turn() {
	local mine="${TICKET##*/}" f n prev held fd ahead line me now words skip=" " busy need young
	while :; do
		printf -v now '%(%s)T' -1
		printf -v CUTOFF '%(%F %T)T' "$((now - AGED))"
		printf -v young '%(%F %T)T' "$((now - GROWS))"
		line=""
		read -r line <"$TICKET" || true
		busy=0 need=3000 SHORT=""
		is_tests "$WHAT" && need=5000
		((SMALL)) && need=$SMALL_MB
		card_rank "$line"
		me="$RANK"
		prev="" held="" ahead=0
		for f in "$QUEUE"/[0-9]*; do
			n="${f##*/}"
			[[ -e "$f" && "$n" != "$mine" && "$skip" != *" $n "* ]] || continue
			{ exec {fd}<"$f"; } 2>/dev/null || continue
			line=""
			read -r line <&"$fd" || true
			if [[ "${line#* }" == parked\ * ]]; then # judged by its line: another waiter's probe may hold its flock
				if parked_ticket "$f" "$line"; then
					card_rank "$line" # a parked place counts for HOLD s: then it keeps only its number
					parked_ticket "$f" "$line" "$HOLD" &&
						{ ((RANK < me)) || { ((RANK == me)) && [[ "$n" < "$mine" ]]; }; } && ahead=$((ahead + 1))
				elif "$FLOCK" -n "$fd"; then
					rm -f "$f"
				fi
			elif "$FLOCK" -n "$fd"; then
				read -r line <"$f" || true # it may have parked since we read it
				if [[ "$line" == *" board" ]]; then
					skip+="$n "
				elif [[ "${line#* }" != parked\ * ]]; then
					rm -f "$f"
				fi
			elif [[ "${line#* }" == held\ * ]]; then
				held="$f" ahead=$((ahead + 1)) busy=1
				[[ "${line##* since }" > "$young" ]] && need=$((need + $(ahead_grows "$line")))
			else
				card_rank "$line"
				if ((RANK < me)) || { ((RANK == me)) && [[ "$n" < "$mine" ]]; }; then
					prev="$f" ahead=$((ahead + 1)) busy=1 need=$((need + $(ahead_grows "$line")))
				fi
			fi
			exec {fd}<&-
		done
		AHEAD="$ahead"
		other_lane
		if ((ahead < SLOTS)); then
			((busy)) || break
			room
			((ROOM < need)) || break
			SHORT="; a slot is free but memory is short: $ROOM MB left, $need MB needed"
		fi
		over_cap && park
		words="-w $RECHECK"
		if [[ -n "$held" ]]; then
			prev="$held" words="$(limit)"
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
