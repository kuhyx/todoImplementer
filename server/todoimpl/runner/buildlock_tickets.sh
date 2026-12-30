#!/bin/bash
# The build queue's tickets: writing one, joining the queue and taking a parked place back, sourced by
# buildlock_queue.sh (whose header gives the protocol and the variables these read).

# A waiter looks at every ticket each few seconds and a hundred of them wait, so a look starts no process per
# ticket: `owned` and `parked_mtimes` answer what `flock` and `stat` did for each one, at 5700 forks a second.

# owned FILE LINE: true when the pid on FILE's line has FILE open, so it lives and need not be asked with `flock`.
# false says nothing: ask `flock`. Our own pid does not count: we have the ticket open to read it.
owned() {
	local pid="${2%% *}" open
	[[ "$pid" =~ ^[0-9]+$ && "$pid" != "$$" ]] || return 1
	for open in "/proc/$pid/fd/"*; do
		[[ "$open" -ef "$1" ]] && return 0
	done
	return 1
}

# When each ticket was parked, read in one go for one look; empty outside it.
declare -gA MTIMES=()
parked_mtimes() {
	((${#MTIMES[@]})) && return 0
	local at file
	while read -r at file; do
		MTIMES["$file"]="$at"
	done < <(stat -c '%Y %n' "$QUEUE"/[0-9]* 2>/dev/null)
}

# parked_ticket FILE LINE [S]: true when LINE (FILE's, whose flock we hold) was parked less than S (PARK) s ago.
parked_ticket() {
	local now at="${MTIMES[$1]:-}" limit="${3:-$PARK}"
	[[ "${2#* }" == parked\ * ]] || return 1
	printf -v now '%(%s)T' -1
	# parked again since we read it? an old time never drops a place
	if [[ -z "$at" ]] || ((limit == PARK && now - at >= limit)); then
		at="$(stat -c %Y "$1" 2>/dev/null || echo 0)"
	fi
	((now - at < limit))
}

# read_most: set MOST to the builds the PC holds at once and MOSTS to what the board says of each ticket
# (company.py). No server or an old file: SLOTS, as before. A small job needs no such room. Needs `now` of wait_turn.
MOSTS=""
read_most() {
	local until="" pc=""
	MOST="$SLOTS" MOSTS=""
	((SMALL)) && return 0
	{ read -r until pc MOSTS <"$HERE/build.most"; } 2>/dev/null || true
	if [[ "$until" =~ ^[0-9]+$ && "$pc" =~ ^[0-9]+$ ]] && ((until >= now)); then
		MOST="$pc" MOSTS=" $MOSTS "
	else
		MOSTS=""
	fi
}

# with_most TICKET:PID: lower MOST to what the board says of this ticket; 1 when it has not seen it yet.
with_most() {
	[[ -n "$MOSTS" ]] || return 0
	local word="${MOSTS#* "$1"=}"
	[[ "$word" == "$MOSTS" ]] && word=1
	word="${word%% *}"
	((word < MOST)) && MOST="$word"
	return 0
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

# write_ticket PATH STATE [SINCE]: what `--queue` and the hold ceiling read; rewritten in place, never replaced,
# because the owner's flock is on this inode. CARD may be unset: a wrapper older than this lib (T2516).
write_ticket() {
	local now="${3:-}"
	[[ "$now" == [0-9]* ]] || printf -v now '%(%F %T)T' -1
	printf '%s %s %s (%s) since %s\n' "$$" "$2" "${CARD:-${TODOIMPL_BUILD_CARD:-?}}" "${WHAT:0:120}" "$now" >"$1"
}

# A job of several builds (an app's release: its Dart code, its lint, its package) arrived once. With
# TODOIMPL_BUILD_PLACE=<file> each next build takes the number and the wait start of the one before it, while that one
# ended less than PARK s ago; else each step waited out the whole queue again (three times 70 builds, 2026-12-30).
SINCE="" PLACE="" # the wait start and the ticket file

# keep_place: note the place of the ticket we drop, for the job's next build.
keep_place() {
	[[ -n "${TODOIMPL_BUILD_PLACE:-}" && -n "$SINCE" ]] || return 0
	{ printf '%s %s\n' "$TICKET" "$SINCE" >"$TODOIMPL_BUILD_PLACE"; } 2>/dev/null || true
}

# kept_place: set PLACE and SINCE to this job's place in this queue; false when it has none or it is taken.
kept_place() {
	local file="${TODOIMPL_BUILD_PLACE:-}" at now
	[[ -n "$file" && -s "$file" ]] || return 1
	at="$(stat -c %Y "$file" 2>/dev/null)" || return 1
	printf -v now '%(%s)T' -1
	((now - at < PARK)) || return 1
	{ read -r PLACE SINCE <"$file"; } 2>/dev/null || return 1
	[[ "${PLACE%/*}" == "$QUEUE" && "${PLACE##*/}" =~ ^[0-9]+$ && ! -e "$PLACE" ]]
}

# take_ticket [claim]: join the queue under the queue lock with the next number; stale temp files go first.
# `claim`: first take back this command's own parked place (a repeat after exit 75).
# TODOIMPL_BUILD_FIRST=1 (only the live page's build, deploy_page.sh) goes before every waiter: the number before the
# first one, with a wait start that ranks as high. Wrappers that wait already know both; a held build is never cut.
take_ticket() {
	local qfd f first="" last=0 next since=""
	mkdir -p "$QUEUE"
	exec {qfd}>>"$QLOCK"
	"$FLOCK" "$qfd"
	rm -f "$QUEUE"/.new.*
	if [[ "${1:-}" == claim ]] && claim_parked; then
		exec {qfd}>&-
		read -r f <"$TICKET" && SINCE="${f##* since }"
		return 0
	fi
	for f in "$QUEUE"/[0-9]*; do [[ -e "$f" ]] && last="${f##*/}" && first="${first:-$last}"; done
	next=$((10#$last + 1))
	if [[ "${TODOIMPL_BUILD_FIRST:-}" == 1 && -n "$first" ]] && ((10#$first > 0)); then
		next=$((10#$first - 1))
		printf -v since '%(%s)T' -1
		printf -v since '%(%F %T)T' "$((since - AGED))"
	elif kept_place; then
		next=$((10#${PLACE##*/})) since="$SINCE"
	fi
	printf -v TICKET '%s/%012d' "$QUEUE" "$next"
	exec {TFD}>"$QUEUE/.new.$$"
	"$FLOCK" "$TFD"
	[[ -n "$since" ]] || printf -v since '%(%F %T)T' -1
	SINCE="$since"
	write_ticket "$QUEUE/.new.$$" wait "$since"
	mv -f "$QUEUE/.new.$$" "$TICKET"
	exec {qfd}>&-
}
