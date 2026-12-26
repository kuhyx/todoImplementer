#!/bin/bash
# Run one build tool under the board's machine-wide build lock (DOCS-turns-builds.md).
# Usage: buildlock.sh <tool> [args...] | --queue | --flock <flock args>; the shims in ./shims call it. Builds
# run in arrival order through flocked tickets in build.queue, then take a free one of SLOTS slot locks
# (build.lock, build.lock.1, ...; each with <lock>.holder; protocol: buildqueue.py, T2419). Only
# this bash holds the lock fds: the tool runs without them, so a daemon it leaves never keeps the lock.
set -euo pipefail

readonly HERE="${BASH_SOURCE[0]%/*}"
readonly SHIMS="$HERE/shims"
LOCK="$HERE/build.lock" # LOCK, HOLDER, SLOTS, QUEUE, QLOCK: small_lane changes them
HOLDER="$HERE/build.lock.holder"
SLOTS="${TODOIMPL_BUILD_SLOTS:-@SLOTS@}" # filled in by buildlock.py from SLOTS; tests pin it
readonly RECHECK=2 # s a waiter blocks on one ticket or slot before it looks again (more than one slot)
CAP="${TODOIMPL_BUILD_CAP:-0}"
[[ "$CAP" =~ ^[0-9]+$ ]] || CAP=0
readonly CAP # a card's turn sets it (buildlock.turn_env): s one call may wait for its turn
readonly PARK=120 # s a parked place (the call that hit CAP) is kept for the same command to run again
SLOT_HOLDER="$HOLDER"
QUEUE="$HERE/build.queue"
QLOCK="$HERE/build.queue.lock"
readonly SHELLS=" bash sh zsh dash ksh fish node "
readonly SERVES=" dev serve start preview watch mcp-server "
readonly FETCHES=" pip sync lock add remove venv python " # uv commands that only fetch packages (is_light)
readonly SDKTOOLS=' com\.android\.(sdklib\.tool|tools\.apk\.analyzer)\.[A-Za-z.]+Cli '
readonly ASKS='^((fvm )?(flutter|dart) --version|fvm api|cargo metadata) '
readonly LINTERS=" @LINTERS@ " # filled in by buildlock.py from LINTERS (lanes.py shares it)
readonly PREFIXES=" env nice nohup timeout ionice stdbuf time setsid capped.sh "
readonly TEST_JOBS="${TODOIMPL_TEST_JOBS:-4}" # `flutter test` width when the caller names none (its default is half the cores)
readonly GRADLE_NOW=@GRADLE@ # filled in by buildlock.py from TUNING
readonly GRADLE_OLD="${GRADLE_NOW%%jvmargs=*}jvmargs=" # what the board set before, up to the heap (see its use)
REAL=""
BIN=""
ARGS=()
PARTS=() # what runs the tool instead of the tool itself: flutter_parts.py, for one compile of all test files (tune)
# A build is batch work: it yields CPU to claude and the desktop (idle IO class where ionice exists).
# `nice -n` adds to the shim's own niceness, which ananicy-cpp sets to -4 for every bash (T2497): 39 lands on
# 19 from any start, since the kernel clamps at 19.
LOW=(nice -n 39)
command -v ionice >/dev/null && LOW+=(ionice -c 3)
FLOCK=""
TICKET=""
TFD=""
WHAT=""
CARD="?" OWNER="?" # the ticket's card, the holder line's owner: whose (buildlock_queue.sh) sets both
CHILD=""
RELEASED=0
SAID=0
AHEAD=0
DEADLINE=0
UNLOCKED=0
# shellcheck source-path=SCRIPTDIR source=buildlock_queue.sh
source "$HERE/buildlock_queue.sh"

# find_real NAME: set REAL to the first NAME on PATH that is not one of our shims.
find_real() {
	local dir
	local -a dirs
	IFS=: read -ra dirs <<<"$PATH"
	for dir in "${dirs[@]}"; do
		[[ -n "$dir" && -x "$dir/$1" && ! -d "$dir/$1" ]] || continue
		[[ "$dir/$1" -ef "$SHIMS/$1" ]] && continue
		[[ -e "$dir/../buildlock.sh" ]] && continue # another root's shim (a board session's PATH): T2391
		REAL="$dir/$1"
		return 0
	done
	return 1
}

# in_gate: true inside a git hook that kuhyx/utils gate_cap.sh limits to 10 s, 2 GiB and 3 threads. Waiting
# here would use up its 10 s and fail the commit. Read from the cgroup: only that slice has the limits, and a
# variable could be set by anyone.
in_gate() {
	local line
	while IFS= read -r line; do
		[[ "$line" == */gatecap.slice/* ]] && return 0
	done </proc/self/cgroup
	return 1
}

# needs_lock TOOL ARGS...: false for a version/help probe and for a long-running server, which would hold the
# lock for as long as it serves (T2516): `dev`, `serve`, `start`, `preview`, `watch`, `mcp-server` (also after
# `run`), a package runner's `[exec|dlx|x] <bin> <one of those>`, `vite` but `vite build|optimize`, `firebase
# emulators:start` and a Firebase emulator jar (`java -jar ~/.cache/firebase/emulators/...`), and `dart [run]
# FILE.dart` when FILE itself binds a server socket.
needs_lock() {
	local tool="${1##*/}" sub word bin=""
	shift
	if (($# == 1)); then
		case "$1" in --version | -version | version | --help | -h | -V | help) return 1 ;; esac
	fi
	sub="${1:-}"
	[[ "$sub" == run ]] && sub="${2:-}"
	[[ "$SERVES" == *" $sub "* ]] && return 1
	case "$tool" in
	java)
		while (($#)) && [[ "$1" != -jar ]]; do shift; done
		word="${2:-}"
		[[ "$word" == */firebase/emulators/* || "${word##*/}" == *-emulator-*.jar ]] && return 1
		return 0
		;;
	dart)
		for word in "$@"; do
			[[ "$word" == run || "$word" == -* ]] && continue
			[[ "$word" == *.dart ]] && grep -qsE '\b(HttpServer|ServerSocket|SecureServerSocket)\.bind(Secure)?\(' "$word" && return 1
			return 0
		done
		return 0
		;;
	vite) bin=vite ;;
	pnpm | npm | yarn)
		[[ " run exec dlx x " == *" ${1:-} "* ]] && shift
		while [[ "${1:-}" == -* ]]; do shift; done
		[[ " add install i remove rm uninstall update up upgrade link why info view create init " == *" ${1:-} "* ]] &&
			return 0
		bin="${1:-}"
		shift || true
		;;
	esac
	[[ "$bin" == firebase && "${1:-}" == emulators:start ]] && return 1
	for word in "$@"; do
		[[ "$bin" == vite && ("$word" == build || "$word" == optimize) ]] && return 0
		[[ "$word" == -* || "$bin" == vite ]] && continue
		[[ "$SERVES" == *" $word "* ]] && return 1
		return 0
	done
	[[ "$bin" != vite ]]
}

# is_light TOOL ARGS...: true for `uv run [options] <linter> ...` and `flutter|dart analyze`: a linter only
# reads the tree (T2415). Also for a uv command of FETCHES: it downloads and unpacks wheels, which needs the
# network, not the CPU (a 158 MB wheel at 300 KB/s held a slot for 8.5 min, 931dbccf). A package it builds from
# source still queues: cargo, cmake and ninja are shims of their own. `flutter|dart pub get` is the same: it
# resolves and unpacks packages and compiles nothing (8c36dae9). `dart format` is one short process that only
# parses: two files, a second of work, stood 40th of 49. The Android SDK's own java tools (SDKTOOLS) download
# or read packages: one fetched system image held a slot for 67 s (d17fae27). ASKS only print facts (556f758b).
is_light() {
	[[ "${1##*/} ${*:2:3} " =~ $ASKS ]] && return 0
	[[ "${1##*/}" == java && " $* " =~ $SDKTOOLS ]] && return 0
	[[ "${1##*/}" == flutter || "${1##*/}" == dart ]] && [[ "${2:-}" == analyze ]] && return 0
	[[ "${1##*/}" == fvm && "${2:-}" =~ ^(flutter|dart)$ && "${3:-}" == analyze ]] && return 0
	[[ "${1##*/}" == dart && "${2:-}" == format ]] && return 0
	[[ "${1##*/}" == fvm && "${2:-} ${3:-}" == "dart format" ]] && return 0
	[[ "${1##*/}" =~ ^(flutter|dart)$ && "${2:-} ${3:-}" == "pub get" ]] && return 0
	[[ "${1##*/}" == fvm && "${2:-}" =~ ^(flutter|dart)$ && "${3:-} ${4:-}" == "pub get" ]] && return 0
	[[ "${1##*/}" == uv && "$FETCHES" == *" ${2:-} "* ]] && return 0
	[[ "${1##*/}" == uv && "${2:-}" == run ]] || return 1
	shift 2
	while (($#)); do
		case "$1" in
		--with | --with-editable | --with-requirements | --project | --directory | --python | -p | --extra | \
			--group | --only-group | --package | --env-file | --index | --default-index | -w) shift 2 || return 1 ;;
		-*) shift ;;
		*) [[ "$LINTERS" == *" $1 "* ]] && return 0 || return 1 ;;
		esac
	done
	return 1
}

# is_script TOOL ARGS...: true when TOOL (after env/nice/timeout-like prefixes) runs a whole script: a shell,
# python or node with a script file, `-c` or stdin, or a script given by its path. `python -m x` is one tool.
is_script() {
	local word skip=0 prefixed=0
	for word in "$@"; do
		((skip)) && skip=0 && continue
		if ((prefixed)); then
			case "$word" in
			-n | -c | -s | -k | -i | -o | -e | -p | -u) skip=1 && continue ;;
			-* | *=* | [0-9]*) continue ;;
			esac
		fi
		[[ " $PREFIXES " == *" ${word##*/} "* ]] && prefixed=1 && continue
		[[ "$word" == */* && ! -d "$word" ]] && return 0
		[[ "$SHELLS" == *" $word "* ]] && return 0
		[[ "$word" == python* || "$word" == pypy* ]] || return 1
		prefixed=0
		break
	done
	local seen=0
	for word in "$@"; do
		((seen)) || {
			[[ "$word" == python* || "$word" == pypy* ]] && seen=1
			continue
		}
		case "$word" in -m) return 1 ;; -X | -W) skip=1 ;; -c | -) return 0 ;; -*) ;; *) ((skip)) && skip=0 || return 0 ;; esac
	done
	return 0
}

# quiet TOOL ARGS...: a headless godot gets no display. Godot's Linux alert (OS::alert) runs zenity or
# kdialog even under --headless, so a board turn's "no main scene" put a modal ALERT! on kuhy's screen,
# and godot blocked until it was clicked away (e5f5267e-23, 2026-12-04); with no display it goes to stderr.
quiet() {
	[[ "${1##*/}" == godot* ]] || return 0
	local word
	for word in "${@:2}"; do
		if [[ "$word" == --headless || "$word" == --display-driver=headless ]]; then
			unset DISPLAY WAYLAND_DISPLAY
			return 0
		fi
	done
	[[ " ${*:2} " == *" --display-driver headless "* ]] && unset DISPLAY WAYLAND_DISPLAY
	return 0
}

# one_compile ARGS...: true when a `flutter test` with these ARGS can compile all its files at once: the package
# asks for it (a `# buildlock: one-compile` line in ./dart_test.yaml) and nothing in ARGS needs an engine per
# file. Flutter compiles the files one after another otherwise, 67 of them for 60 s (38ffe144).
one_compile() {
	grep -qsx '# buildlock: one-compile' dart_test.yaml || return 1
	local word files=0
	for word in "$@"; do
		case "$word" in
		--*experimental-faster-testing | --*coverage* | --start-paused | --enable-vmservice | --platform* | \
			-d | --device-id* | integration_test*) return 1 ;;
		*.dart) files=$((files + 1)) ;;
		esac
	done
	((files != 1)) # flutter compiles a single file the plain way and says so
}

# tune TOOL ARGS...: set ARGS to the whole command line, with `--concurrency=$TEST_JOBS` after `flutter test`
# (also `fvm flutter test`) unless the caller already set a width (-j, --concurrency): an unbounded run starts
# one flutter_tester per half the cores, about 12 on this PC, for every card at once. A package that asks for it
# gets one compile for all its test files (one_compile), and flutter_parts.py then runs a big suite as several
# flutter runs side by side, since one compile also means one thread for all tests (1b05a45d).
tune() {
	local -a words=("$@") extra=()
	local at=0 i wide=0
	ARGS=("$@")
	quiet "$@"
	web_width "$@"
	case "${words[0]##*/}" in
	flutter) at=1 ;;
	fvm) [[ "${words[1]:-}" == flutter ]] && at=2 ;;
	esac
	((at)) && [[ "${words[at]:-}" == test ]] || return 0
	for ((i = at + 1; i < ${#words[@]}; i++)); do
		[[ "${words[i]}" == -j* || "${words[i]}" == --concurrency* ]] && wide=1
	done
	((wide)) || extra+=("--concurrency=$TEST_JOBS")
	local -a parts=()
	[[ -x /usr/bin/python3 && -e "$HERE/flutter_parts.py" ]] && parts=(/usr/bin/python3 -IS "$HERE/flutter_parts.py")
	if one_compile "${words[@]:at+1}"; then
		extra+=(--experimental-faster-testing)
		PARTS=("${parts[@]}")
	elif [[ " ${words[*]:at+1} " == *" --coverage"* ]] && grep -qsxE '# buildlock: (one-bundle-coverage|coverage-parts)' dart_test.yaml; then
		PARTS=("${parts[@]}") # the faster mode cannot measure coverage: one generated test file does (2637d18d)
	fi
	ARGS=("${words[@]:0:at+1}" "${extra[@]}" "${words[@]:at+1}")
}

# release: hand the lock on (holder line, build.lock, then the ticket); once only.
release() {
	((RELEASED)) && return 0
	RELEASED=1
	: >"$SLOT_HOLDER"
	exec 9>&-
	drop_ticket
}

# cut: the server's hold ceiling saw this build do nothing for 2 min (holdceiling.py); the tool runs on.
cut() {
	release
	echo "buildlock: released the build lock: ${WHAT:0:120} did nothing for 2 min; it runs on without it" >&2
}

run_locked() {
	((CAP)) && DEADLINE=$((SECONDS + CAP)) && fit_scope
	take_ticket claim
	wait_turn
	take_slot
	local now
	printf -v now '%(%F %T)T' -1
	printf '%s (%s) since %s\n' "$OWNER" "${WHAT:0:120}" "$now" >"$SLOT_HOLDER.$$"
	mv -f "$SLOT_HOLDER.$$" "$SLOT_HOLDER"
	write_ticket "$TICKET" held
	export TODOIMPL_BUILD_LOCK_HELD=1 TODOIMPL_BUILD_SHARE="$SHARE" # flutter_parts.py reads the share
	trap cut USR1
	trap '[[ -n "$CHILD" ]] && kill -TERM "$CHILD" 2>/dev/null' TERM INT
	trap '[[ -n "$CHILD" ]] && kill -HUP "$CHILD" 2>/dev/null' HUP
	tune "$@"
	# A card opened before a deploy has the Gradle flags of its start: 69 s for a 42 s build (9b61aed5). An app store
	# release, in a unit of its own, has none: 340 s of CPU, not 142 (b146b6a9).
	case "${GRADLE_OPTS:-}" in
	"" | "$GRADLE_OLD-Xmx3g" | "$GRADLE_OLD"'"-Xmx3g -XX:+UseSerialGC -XX:TieredStopAtLevel=1 -XX:ReservedCodeCacheSize=256m"')
		export GRADLE_OPTS="$GRADLE_NOW"
		;;
	esac
	{ exec 6<&0; } 2>/dev/null || exec 6</dev/null
	"${LOW[@]}" "${PARTS[@]}" "$BIN" "${ARGS[@]:1}" <&6 6<&- {TFD}>&- 9>&- &
	CHILD=$!
	exec 6<&-
	local rc again
	while :; do
		rc=0
		wait "$CHILD" || rc=$?
		((rc > 128)) || break
		kill -0 "$CHILD" 2>/dev/null && continue # a trap woke us; the tool still runs
		again=0
		wait "$CHILD" 2>/dev/null || again=$?
		((again != 127)) && rc=$again
		break
	done
	release
	exit "$rc"
}

main() {
	(($#)) || {
		echo "usage: buildlock.sh <tool> [args...] | --queue | --flock <flock args>" >&2
		exit 2
	}
	find_real flock || {
		echo "buildlock: flock not found on PATH" >&2
		exit 127
	}
	FLOCK="$REAL"
	whose
	case "$1" in
	--queue) show_queue && small_lane && show_queue "small " && exit 0 ;;
	--flock) shift && guard_flock "$@" ;;
	esac
	WHAT="$*"
	if [[ "${TODOIMPL_BUILD_LOCK_HELD:-}" != 1 ]] && needs_lock "$@" && is_script "$@"; then
		if [[ "${TODOIMPL_BUILD_SCRIPT_UNLOCKED:-}" == "$WHAT" ]]; then
			# The script ran unlocked and wrapped itself again (siege's hold_build_lock finds the godot shim
			# first on PATH): running it unlocked once more would exec in a loop forever (T2642). Hold the
			# lock for it as it asks; the hold ceiling still hands the lock on when it idles.
			echo "buildlock: ${WHAT:0:120} wraps itself in the build lock: holding the lock for the whole script" >&2
		else
			# Never fail a caller (a repo gate wraps itself this way): run it unlocked, shims first (T2165).
			echo "buildlock: not holding the build lock for a whole script (${WHAT:0:120}): it runs unlocked and" \
				"each heavy tool inside takes the lock itself; lock each heavy command on its own (buildlock.sh" \
				"flutter build apk), or run the script plainly with PATH passed on (systemd-run -E PATH -E" \
				"TODOIMPL_BUILD_CARD)" >&2
			[[ "$PATH" == "$SHIMS":* ]] || export PATH="$SHIMS:$PATH"
			export TODOIMPL_BUILD_SCRIPT_UNLOCKED="$WHAT"
			[[ "$1" == */* ]] && exec "$@"
			UNLOCKED=1
		fi
	fi
	find_real "$1" || {
		echo "buildlock: $1 not found on PATH" >&2
		exit 127
	}
	if [[ "${TODOIMPL_BUILD_LOCK_HELD:-}" == 1 || "$UNLOCKED" == 1 ]] || ! needs_lock "$@" || is_light "$@" || in_gate; then
		tune "$@"
		exec "${PARTS[@]}" "$REAL" "${ARGS[@]:1}"
	fi
	BIN="$REAL"
	is_small "$@" && small_lane
	run_locked "$@"
}

main "$@"
