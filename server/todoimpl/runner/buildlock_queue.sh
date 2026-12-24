#!/bin/bash
# The build lock's ticket queue and the `flock` guard, sourced by buildlock.sh (same protocol: buildqueue.py).
# A waiter takes the next numbered ticket in build.queue under build.queue.lock and holds an flock on it while
# it waits and while it builds; it goes once fewer than SLOTS live tickets are ahead (T2419), then takes a free
# slot lock (take_slot). A ticket whose flock
# we get is dead (killed, rebooted) and is removed, except a board check's (` board`), kept for its restarted
# server (T2168). The fds here are picked by bash ({var}), so a caller's fd 7 or 8 is never clobbered.
# Needs from the wrapper: HERE QUEUE QLOCK LOCK HOLDER SLOTS RECHECK FLOCK WHAT, and the globals TICKET TFD SAID
# SLOT_HOLDER CARD OWNER, and from the caller CAP (s one call may wait; 0: as long as it takes) and DEADLINE.
#
# A card's build that waits CAP s ends with exit 75 and parks its ticket (`parked`, kept PARK s, its flock
# released): the same command run again takes that ticket back and keeps its place; a parked ticket still
# counts as ahead for the others for those PARK s. Only run_locked sets DEADLINE: board checks (buildqueue.py)
# and a hand-held `flock` wait as long as it takes.
#
# Priority first (T2683, buildqueue.py): a waiter counts as ahead every held ticket and every waiter that goes
# before it by (rank, number); the rank is the card's `priority` file in its run dir (high 0, medium 1, low 2,
# unknown medium), and a waiter whose `since` is AGED s old ranks as high. A held build is never cut.

AGED=600            # s a waiter waits, then ranks as high whatever its priority (buildqueue.AGED)
LEVEL_FILE=priority # a run dir's one-word priority (buildqueue.LEVEL_FILE)
GROWS=25            # s after its start in which a build may still grow to its full memory (buildqueue.GROWS)
ROOM=0              # MB a new build may use; room sets it
SHORT=""            # why a waiter with a free slot still waits; wait_turn sets it
CUTOFF=""           # the `since` at or before which a waiter is aged; wait_turn sets it each look

# room: set ROOM to the MB a new build may use: the PC's available memory, or what is left under a memory cap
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
	while IFS= read -r dir; do [[ "$dir" == 0::* ]] && break; done </proc/self/cgroup
	dir="${dir#0::}"
	while [[ "$dir" == /?* ]]; do
		max="" now=""
		{ read -r max <"/sys/fs/cgroup$dir/memory.max" && read -r now <"/sys/fs/cgroup$dir/memory.current"; } 2>/dev/null || true
		if [[ "$max" =~ ^[0-9]+$ && "$now" =~ ^[0-9]+$ ]]; then
			while read -r key value; do
				[[ "$key" == inactive_file || "$key" == slab_reclaimable ]] && now=$((now - value))
			done <"/sys/fs/cgroup$dir/memory.stat"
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

# slot_lock N: print slot N's lock file (slot 0 is build.lock, which old wrappers take).
slot_lock() {
	if (($1)); then echo "$LOCK.$1"; else echo "$LOCK"; fi
}

# limit: the flock timeout words for one wait: none with one slot (wait as long as it takes).
limit() {
	((SLOTS > 1 || CAP > 0)) && echo "-w $RECHECK"
	return 0
}

# held_by: print the holder lines of the slots that are taken.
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

# park: this call has waited its CAP s: say the place and who holds the slots, park the ticket, exit 75.
park() {
	local f n=0 line=""
	for f in "$QUEUE"/[0-9]*; do [[ -e "$f" ]] && n=$((n + 1)); done
	read -r line <"$TICKET" || true
	write_ticket "$TICKET" parked "${line##* since }" # the wait start stays: aging counts on (T2683)
	exec {TFD}>&-
	exec 9>&-
	echo "buildlock: queued: position $((AHEAD + 1)) of $n, held by $(held_by); run the same command again within" \
		"$PARK s to keep your place (waited $CAP s: one call waits at most that long)$SHORT" >&2
	exit 75
}

# parked_ticket FILE LINE: true when LINE (FILE's, whose flock we hold) is a parked place still within PARK s.
parked_ticket() {
	local now
	[[ "${2#* }" == parked\ * ]] || return 1
	printf -v now '%(%s)T' -1
	((now - $(stat -c %Y "$1" 2>/dev/null || echo 0) < PARK))
}

# claim_parked: take back the ticket this same command (and card) parked, if it is still there; sets TICKET, TFD.
claim_parked() {
	local f fd line
	for f in "$QUEUE"/[0-9]*; do
		[[ -e "$f" ]] || continue
		{ exec {fd}<>"$f"; } 2>/dev/null || continue
		if "$FLOCK" -n "$fd" && [[ "$f" -ef "/proc/$$/fd/$fd" ]]; then
			read -r line <&"$fd" || true
			if parked_ticket "$f" "$line" && [[ "${line#* }" == "parked $CARD (${WHAT:0:120}) since "* ]]; then
				TICKET="$f" TFD="$fd"
				write_ticket "$f" wait "${line##* since }" # it keeps its wait start: aging counts on
				return 0
			fi
		fi
		exec {fd}<&-
	done
	return 1
}

# take_slot: take a free slot lock on fd 9 and set SLOT_HOLDER; all busy (an old wrapper, a hand-held lock):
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

# whose: set CARD (the ticket's) and OWNER (the holder line's). With no TODOIMPL_BUILD_CARD (a systemd-run job,
# a script that dropped the env) a board run dir under HERE names the card (an umbrella child its own), else
# the git repo the command runs in (a `.claude/worktrees/*` one: its repo) names the holder line only, since the
# hold ceiling and heavy-build report read the ticket's card as a card id (T2516); `?` when neither is known.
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

# grown LINE: print the MB a ticket's build may still take.
grown() {
	if is_tests "$1"; then echo 10000; else echo 3000; fi
}

# wait_turn: wait until fewer than SLOTS tickets go before ours (T2683): every live held one, and every live
# waiter or parked place whose (rank, number) is lower than ours. Each look settles the dead ones (removed; a
# kept board place is passed over). It blocks on a held ticket when there is one (one slot: until it ends),
# else on the last waiter ahead for RECHECK s, then it counts again: any build that ends lets it on (T2420),
# and ranks change as waiters age or kuhy picks a priority.
#
# Memory too (kuhy, 2026-12-24: "so they do not eat up all ram again"): with another live build before it, a
# build also waits until ROOM holds what it needs plus what the builds before it may still take: a waiter ahead
# and one that started within GROWS s have not grown yet. The only live build always goes, so nothing starves.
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
		card_rank "$line"
		me="$RANK"
		prev="" held="" ahead=0
		for f in "$QUEUE"/[0-9]*; do
			n="${f##*/}"
			[[ -e "$f" && "$n" != "$mine" && "$skip" != *" $n "* ]] || continue
			{ exec {fd}<"$f"; } 2>/dev/null || continue
			line=""
			read -r line <&"$fd" || true
			if "$FLOCK" -n "$fd"; then
				if [[ "$line" == *" board" ]]; then
					skip+="$n "
				elif parked_ticket "$f" "$line"; then
					card_rank "$line" # a parked place counts until its PARK s run out
					((RANK < me)) || { ((RANK == me)) && [[ "$n" < "$mine" ]]; } && ahead=$((ahead + 1))
				else
					rm -f "$f"
				fi
			elif [[ "${line#* }" == held\ * ]]; then
				held="$f" ahead=$((ahead + 1)) busy=1
				[[ "${line##* since }" > "$young" ]] && need=$((need + $(grown "$line")))
			else
				card_rank "$line"
				if ((RANK < me)) || { ((RANK == me)) && [[ "$n" < "$mine" ]]; }; then
					prev="$f" ahead=$((ahead + 1)) busy=1 need=$((need + $(grown "$line")))
				fi
			fi
			exec {fd}<&-
		done
		AHEAD="$ahead"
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
}

drop_ticket() {
	rm -f "$TICKET"
	exec {TFD}>&-
}

# live_ticket: true when any ticket's owner is alive (waiting or building).
live_ticket() {
	local f fd
	for f in "$QUEUE"/[0-9]*; do
		[[ -e "$f" ]] || continue
		{ exec {fd}<"$f"; } 2>/dev/null || continue
		if ! "$FLOCK" -n "$fd"; then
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
		if "$FLOCK" -n "$fd"; then
			read -r line <&"$fd" || true
			[[ "$line" == *" board" ]] || rm -f "$f"
		else
			read -r line <"$f" || true
			n=$((n + 1))
			read -r pid rest <<<"$line" || true
			echo "$n ${rest:-wait ? () since ?} pid ${pid:-0}"
		fi
		exec {fd}<&-
	done
}

# guard_flock ARGS...: the `flock` shim (T2167). A hand-held flock on build.lock queues like any build: a
# blocking one waits for its turn, then takes the lock (it stays on the caller's fd); `-n` fails while anyone
# is queued. A flock on the holder file or the queue is refused. Under a held lock it runs as asked.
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
