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
	echo "waiting for build lock held by $(held_by); $1 ahead" >&2
}

# over_cap: true once this call has waited its CAP s.
over_cap() {
	((DEADLINE && SECONDS >= DEADLINE))
}

# park: this call has waited its CAP s: say the place and who holds the slots, park the ticket, exit 75.
park() {
	local f n=0
	for f in "$QUEUE"/[0-9]*; do [[ -e "$f" ]] && n=$((n + 1)); done
	write_ticket "$TICKET" parked
	exec {TFD}>&-
	exec 9>&-
	echo "buildlock: queued: position $((AHEAD + 1)) of $n, held by $(held_by); run the same command again within" \
		"$PARK s to keep your place (waited $CAP s: one call waits at most that long)" >&2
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
				write_ticket "$f" wait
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

# write_ticket PATH STATE: what `--queue` and the hold ceiling read; rewritten in place, never replaced,
# because the owner's flock is on this inode. CARD may be unset: a wrapper older than this lib (T2516).
write_ticket() {
	local now
	printf -v now '%(%F %T)T' -1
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

# wait_turn: wait until fewer than SLOTS live tickets are ahead. Each look settles the dead ones (removed; a
# kept board place is passed over). With one slot it blocks on the nearest live ticket until it ends; with
# more, for RECHECK s, then it counts again, so any build that ends lets it on (T2420).
wait_turn() {
	local mine="${TICKET##*/}" f prev fd ahead line skip=" "
	while :; do
		prev="" ahead=0
		for f in "$QUEUE"/[0-9]*; do
			[[ -e "$f" && "${f##*/}" < "$mine" && "$skip" != *" ${f##*/} "* ]] || continue
			{ exec {fd}<"$f"; } 2>/dev/null || continue
			if "$FLOCK" -n "$fd"; then
				read -r line <&"$fd" || true
				if [[ "$line" == *" board" ]]; then
					skip+="${f##*/} "
				elif parked_ticket "$f" "$line"; then
					ahead=$((ahead + 1)) # a parked place counts until its PARK s run out
				else
					rm -f "$f"
				fi
			else
				prev="$f" ahead=$((ahead + 1))
			fi
			exec {fd}<&-
		done
		AHEAD="$ahead"
		((ahead >= SLOTS)) || break
		over_cap && park
		[[ -n "$prev" ]] || { sleep 1 && continue; } # only parked places ahead: nothing to block on
		{ exec {fd}<"$prev"; } 2>/dev/null || continue
		say_waiting "$ahead"
		# shellcheck disable=SC2046 # limit prints flock words
		"$FLOCK" $(limit) "$fd" && skip=" "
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
