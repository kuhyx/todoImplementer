#!/bin/bash
# The memory a build needs, the memory there is, and who needs every CPU, sourced by buildlock_queue.sh (wait_turn;
# the same rule in buildqueue.py, `_short`). Sets the global ROOM.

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

# is_tests WORDS: true for a `flutter test` of a suite: flutter_parts.py runs it as 2 to 4 flutter runs of 2.5 GB
# each, or as one run of up to 4.6 GB. One that names its test files is one run and takes up to 2 GB (measured 2026-12-24), like other builds.
is_tests() {
	local words='(^|[ (/])flutter ([^)]* )?test([ )]|$)'
	[[ "$1" =~ $words && "$1" != *_test.dart* ]]
}

# whole LINE: true for a ticket line whose C++ build fills every thread (`cmake` also compiles while it configures
# with vcpkg). Beside another build each made the other up to 25 s slower on any threads. A
# capped.sh scope has 2.4 CPUs: false. Same rule: buildroom.whole.
WHOLE='(^|[ (/])(ninja([ )]|$)|cmake .*(--build|vcpkg|VCPKG))'
whole() {
	local group=""
	[[ "$1" =~ $WHOLE ]] || return 1
	{ read -r group <"${TODOIMPL_BUILD_CGROUP_FILE:-/proc/${1%% *}/cgroup}"; } 2>/dev/null || true # tests pin it
	[[ "$group" != */capped-* ]]
}

# grown LINE: print the MB a ticket's build takes at its most, before we can see what it runs.
grown() {
	if is_tests "$1"; then echo 8000; else echo 3000; fi
}

RUN_MB=2500       # MB one flutter run of a test in parts takes (flutter_parts.PART_MB)
SHARED_MB=4600    # MB of the one run whose parts share a compiler (flutter_parts: COMPILER_MB + 4 * TESTER_MB)
BOARD_GROWS=120   # s a board check counts as growing: its ticket names the server, whose tree is not the build's
TOOK=0 RUNS=0     # took sets both

# took PID: set TOOK to the private MB (resident less shared) of PID and all below it, and RUNS to the flutter
# runs a flutter_parts.py among them has going.
took() {
	local todo=("$1") pid f res shared pages=0 kids words below
	RUNS=0
	while ((${#todo[@]})); do
		pid="${todo[-1]}" below=0
		unset 'todo[-1]'
		{ read -r _ res shared _ <"/proc/$pid/statm"; } 2>/dev/null || continue
		pages=$((pages + res - shared))
		for f in "/proc/$pid/task"/*/children; do
			kids=()
			{ read -ra kids <"$f"; } 2>/dev/null || true # the file has no newline
			todo+=("${kids[@]}") below=$((below + ${#kids[@]}))
		done
		((below)) || continue
		words=()
		{ mapfile -d '' -t words <"/proc/$pid/cmdline"; } 2>/dev/null || true
		[[ " ${words[*]:0:4} " == *"/flutter_parts.py "* || "${words[*]:0:2}" == *"/flutter_run parts" ]] && RUNS="$below"
	done
	TOOK=$((pages * 4 / 1024))
}

# held_grows LINE: print the MB a running build may still take: its most, less what its processes hold now. This
# counts for as long as it runs: a test in parts takes its most a minute or more after its start, and a rule of
# 25 s let four of them start side by side (17 GB of the board's 18, 2026-12-24). From GROWS s on its flutter runs
# are up, so they say what it takes at its most. Needs `young` of wait_turn.
held_grows() {
	local most since="${1##* since }" old
	most="$(grown "$1")"
	if [[ "$1" == *" board" ]]; then
		printf -v old '%(%s)T' -1
		printf -v old '%(%F %T)T' "$((old - BOARD_GROWS))"
		[[ "${since% board}" > "$old" ]] || most=0
		echo "$most"
		return 0
	fi
	took "${1%% *}"
	if [[ ! "$since" > "$young" ]]; then
		most=3000
		((RUNS > 1)) && most=$((RUNS * RUN_MB))
		((RUNS == 1)) && most="$SHARED_MB"
	fi
	echo $((most > TOOK ? most - TOOK : 0))
}

# The small lane: a package install or a lint needs little memory (install and `npm ci` measured under 0.3 GB,
# 2026-12-24), so it takes none of the SLOTS build slots. It has its own queue and slots, with the same memory
# check.
SMALL_SLOTS=4 # was 2: ten jobs of 0.2 GB stood behind one lint of 2.5 min (2026-12-24); the memory check stays
SMALL_MB=2000  # MB a small job needs free
SMALL_GROWS=1500 # MB a build leaves free for a young small job
SMALL=0
# shellcheck source-path=SCRIPTDIR source=buildlock_web.sh
source "${BASH_SOURCE[0]%/*}/buildlock_web.sh"

# small_uv ARGS...: true for a `uv run` of something ./pyproject.toml names in a `# buildlock: small NAME` line:
# `python -m NAME`, or `pytest` (also `python -m pytest`) on named test files only. A whole suite is a build.
# cs2-coach's list of open ideas, 4 s and 113 MB, stood 47th of 71 (2026-12-24). A flag that takes a value or
# brings packages (--with, --python, ...) is not read here: that call waits as before.
small_uv() {
	[[ "${1:-}" == run ]] || return 1
	shift
	while [[ "${1:-}" =~ ^(--frozen|--locked|--no-sync|--offline|-q|--quiet)$ ]]; do shift; done
	[[ "${1:-}" =~ ^python3?$ && "${2:-}" == -m ]] && shift 2
	local name="${1:-}" word files=0
	[[ "$name" =~ ^[A-Za-z_][A-Za-z0-9_.]*$ ]] || return 1
	grep -qsxF "# buildlock: small $name" pyproject.toml || return 1
	[[ "$name" == pytest ]] || return 0
	for word in "${@:2}"; do
		[[ -d "$word" ]] && return 1
		[[ "${word%%::*}" == *.py ]] && files=$((files + 1))
	done
	((files))
}

# small_dart FILE: true for a Dart script that only touches files: it and the files it imports beside it use only
# `dart:` libraries, and nothing in them starts a process. An import of an import is not read: that script waits.
# foss-phone-suite writes its list of tests with one (one_test.dart) and reads the coverage with another. Each
# stood behind 27 builds for a second of work (2026-12-24).
small_dart() {
	[[ "${1:-}" == *.dart && -f "$1" ]] || return 1
	local dir=. part
	[[ "$1" == */* ]] && dir="${1%/*}"
	local -a parts=()
	mapfile -t parts < <(dart_parts "$1")
	for part in "${parts[@]}"; do
		[[ -f "$dir/$part" && -z "$(dart_parts "$dir/$part")" ]] || return 1
	done
	parts=("$1" "${parts[@]/#/$dir/}")
	! grep -qE "\\bProcess\\b|^(import|export|part) .*['\"]package:" "${parts[@]}"
}

# dart_parts FILE: print the paths FILE imports that have no scheme (`dart:`, `package:`).
dart_parts() {
	sed -nE "s/^(import|export|part) +['\"]([^:'\"]+)['\"].*/\\2/p" "$1"
}

# small_test ARGS...: true for `flutter test` on one named test file. Measured in the queue, one file peaked at
# 0.8-1.3 GB; three files took over 2 GB and whole suites up to 7 GB (2026-12-24). No file, a folder, a second
# file, integration_test and an unknown flag wait as before.
small_test() {
	local word file files=0
	while (($#)); do
		word="$1"
		shift
		case "$word" in
		--no-pub | --coverage) ;;
		--reporter=* | --timeout=* | --concurrency=* | --plain-name=* | --name=*) ;;
		--reporter | -r | --timeout | --concurrency | -j | --plain-name | --name) shift || return 1 ;;
		-*) return 1 ;;
		*)
			file="${word%%\?*}"
			[[ "$file" == *_test.dart && "$file" != *integration_test* && -f "$file" ]] || return 1
			files=$((files + 1))
			;;
		esac
	done
	((files == 1))
}

# small_pure ARGS...: true for `dart test` or `dart run SCRIPT.dart` on 1 to 4 named test files of a package with
# no Flutter SDK in ./pubspec.yaml. One file peaked at 0.3 GB, with coverage 0.7 GB; four took 0.6 and 1.1 GB
# (2026-12-25). No file, a folder, live tests, a browser platform and an unknown flag wait as before.
small_pure() {
	pure_dart || return 1
	local verb="${1:-}" word files=0
	shift
	if [[ "$verb" == run ]]; then
		[[ "${1:-}" == *.dart && -f "$1" ]] || return 1
		shift
	fi
	while (($#)); do
		word="$1"
		shift
		case "$word" in
		--coverage=* | --reporter=* | --timeout=* | --concurrency=* | --plain-name=* | --name=*) ;;
		--reporter | -r | --timeout | --concurrency | -j | --plain-name | -N | --name | -n) shift || return 1 ;;
		-P | --preset | -t | --tags) [[ -n "${1:-}" && "$1" != *live* ]] && shift || return 1 ;;
		-*) return 1 ;;
		*)
			if [[ "${word%%\?*}" == *_test.dart && -f "${word%%\?*}" ]]; then
				[[ "$word" != *live/* ]] || return 1
				files=$((files + 1))
			else
				# A script also takes the files it reports on.
				[[ "$verb" == run && "$word" == *.dart && -f "$word" ]] || return 1
			fi
			;;
		esac
	done
	((files >= 1 && files <= 4))
}

# small_compile ARGS...: true for `dart compile exe|kernel|aot-snapshot FILE.dart -o OUT` in a package with no Flutter
# SDK in ./pubspec.yaml. The gate of utils, 60 files: 2.4 s on one core, 0.2 GB (2027-01-01); it stood 11th of 14,
# and each commit there compiles two of them. `js` and `wasm` are builds: dart2js takes more than 1 GB.
small_compile() {
	[[ $# == 4 && "$1" =~ ^(exe|kernel|aot-snapshot)$ && "$2" == *.dart && -f "$2" && "$3" == -o ]] || return 1
	pure_dart
}

# pure_dart: true in a package that does not name the Flutter SDK.
pure_dart() {
	grep -qs . pubspec.yaml && ! grep -qE '^[^#]*sdk:[[:space:]]*.?flutter' pubspec.yaml
}

# small_browser ARGS...: true for `--with playwright python FILE.py` when FILE starts one browser, once, and
# nothing else: no process, thread or loop around the start, and no import of a file beside it, which is not read
# here. One page of the board peaked at 752 MB in 14 processes and took 37 s, behind 34 builds (2026-12-24).
small_browser() {
	[[ "${1:-}" == --with && "${2:-}" =~ ^playwright(==[0-9.]+)?$ && "${3:-}" =~ ^python3?$ ]] || return 1
	[[ "${4:-}" == *.py && -f "$4" ]] || return 1
	local dir=. name
	[[ "$4" == */* ]] && dir="${4%/*}"
	local more='subprocess|multiprocessing|threading|concurrent|asyncio|async_playwright|importlib|runpy'
	local calls='__import__|exec|eval|system|popen|fork|spawn[a-z]*|exec[lv][a-z]*'
	! grep -qE "\\b(($more)\\b|($calls)\\()" "$4" || return 1
	while IFS= read -r name; do
		[[ -n "$name" && ! -e "$dir/$name.py" && ! -d "$dir/$name" ]] || return 1
	done < <(py_imports "$4")
	one_launch "$4"
}

# py_imports FILE: print the top name of each module FILE imports, one a line; empty for a relative import.
py_imports() {
	sed -nE 's/^[[:space:]]*(import|from)[[:space:]]+(.*)$/\2/p' "$1" |
		sed -E 's/[[:space:]]import[[:space:]].*//; s/[[:space:]]*,[[:space:]]*/\n/g' | sed -E 's/[. ].*//'
}

# one_launch FILE: true when FILE has one `.launch(`, outside every loop, function and lambda (each may run twice).
one_launch() {
	awk '
		/^[[:space:]]*(#|$)/ { next }
		{ match($0, /^[[:space:]]*/); depth = RLENGTH }
		depth <= block { block = -1 }
		/\.(launch|launch_persistent_context|launch_server|connect[a-z_]*)\(/ {
			starts += gsub(/\.(launch|launch_persistent_context|launch_server|connect[a-z_]*)\(/, "&")
			if (block >= 0 || /(^|[^A-Za-z_])(for|while|lambda|def)[^A-Za-z_]/) bad = 1
		}
		block < 0 && /^[[:space:]]*(async[[:space:]]+)?(for|while|def)[^A-Za-z_]/ { block = depth }
		END { exit !(starts == 1 && !bad) }
		BEGIN { block = -1 }
	' "$1"
}

# small_tool TOOL ARGS...: true for short jobs that need little memory: small_test, small_pure, small_browser, `flutter
# gen-l10n`, `dart run coverage:format_coverage`, site_app's smoke.py (one page in one headless browser) and
# todo's MCP kernel (0.2 GB) and a compile in any pure Dart package (small_compile). A repo's coverage run asked for a slot three times, for
# gen-l10n, the tests and format_coverage, each behind ~50 jobs (2026-12-24).
small_tool() {
	[[ "${1##*/}" == fvm ]] && shift
	local tool="${1##*/}"
	case "$tool ${2:-}" in
	"flutter gen-l10n") return 0 ;;
	"flutter test") small_test "${@:3}" ;;
	"dart test") small_pure "${@:2}" ;;
	"dart run") [[ "${3:-}" == coverage:format_coverage ]] || small_dart "${3:-}" || small_pure "${@:2}" ;;
	"dart "*.dart) small_dart "$2" ;;
	"dart compile") [[ "${*:3:3}" == "kernel mcp/todo_mcp.dart -o" && $# == 6 ]] || small_compile "${@:3}" ;;
	"uv run")
		shift 2
		while [[ "${1:-}" =~ ^(-q|--quiet|-s|--script|--no-project|--offline)$ ]]; do shift; done
		[[ "${1:-}" == */site_app/smoke.py ]] || small_browser "$@"
		;;
	*) return 1 ;;
	esac
}

# is_small TOOL ARGS...: true for small_tool, small_uv, `pnpm|npm|yarn [run] install|i|ci|lint|lint:*` and
# `... exec <linter>`, `... exec wrangler d1 migrations apply ... --local` (a local SQLite file, 0.35 GB measured;
# never a remote one) and for a web job whose every command is light (web_run).
is_small() {
	small_tool "$@" && return 0
	[[ "${1##*/}" == uv ]] && { small_uv "${@:2}" && return 0 || return 1; }
	[[ "${1##*/}" =~ ^(pnpm|npm|yarn)$ ]] || return 1
	web_run . 0 "$@" && return 0
	shift
	while [[ "${1:-}" == -* ]]; do
		case "$1" in -C | --dir | --filter | -F | --prefix) shift ;; esac
		shift || break
	done
	[[ "${1:-}" == exec && -n "${2:-}" && "$LINTERS" == *" $2 "* ]] && return 0
	[[ "${1:-}" == exec && "${*:2:4}" == "wrangler d1 migrations apply" && " $* " == *" --local "* &&
		" $* " != *" --remote"* ]] && return 0
	[[ "${1:-}" == run ]] && shift
	[[ "${1:-}" =~ ^(install|i|ci|lint|lint:[A-Za-z0-9_:-]+)$ ]]
}

# small_lane: point the queue, slot and holder names at the small lane's own.
small_lane() {
	SMALL=1 SLOTS="$SMALL_SLOTS"
	QUEUE="$HERE/small.queue" QLOCK="$HERE/small.queue.lock"
	LOCK="$HERE/small.lock" HOLDER="$HERE/small.lock.holder" SLOT_HOLDER="$HERE/small.lock.holder"
}

# ahead_grows LINE: MB a build or waiter of our own lane may still take; a small job is grown after GROWS s.
ahead_grows() {
	if [[ "${1#* }" != held\ * ]]; then
		if ((SMALL)); then echo "$SMALL_GROWS"; else grown "$1"; fi
	elif ((SMALL)); then
		if [[ "${1##* since }" > "$young" ]]; then small_left "${1%% *}" && echo "$LEFT"; else echo 0; fi
	else
		held_grows "$1"
	fi
}

# small_left PID: set LEFT to the MB a young small job may still take: SMALL_GROWS less what its processes hold
# now, which the free memory already lacks. Counted flat, four of them held 6 GB back and build slots stood empty.
small_left() {
	took "$1"
	LEFT=$((SMALL_GROWS > TOOK ? SMALL_GROWS - TOOK : 0))
}

# other_lane: add to wait_turn's `need` what the other lane's young jobs may still take (an older build too would
# keep a job of 0.3 GB waiting for minutes); a small job also sets `busy` when a build runs, so it checks the
# memory then. It reads lines only and takes no flock: the
# owner's /proc entry says it is alive.
other_lane() {
	local f line dir="$HERE/small.queue"
	((SMALL)) && dir="$HERE/build.queue"
	for f in "$dir"/[0-9]*; do
		line=""
		{ read -r line <"$f"; } 2>/dev/null || continue
		[[ "${line#* }" == held\ * && -d "/proc/${line%% *}" ]] || continue
		((SMALL)) && busy=1
		[[ "${line##* since }" > "$young" ]] || continue
		if ((SMALL)); then
			need=$((need + $(grown "$line")))
		else
			small_left "${line%% *}"
			need=$((need + LEFT))
		fi
	done
}
