#!/bin/bash
# Which command needs a build slot: a server or a version probe does not. Sourced by buildlock.sh, tests in
# tests/runner/test_t2516_buildlock_servers.py. Bash only.

readonly SERVES=" dev serve start preview watch mcp-server attach "
# a package script named for what it serves (`php:serve`, `test:watch`). `dev` and `preview` also name a build's target
# there (`build:dev`), so such a script takes a slot
readonly SCRIPT_SERVES=':(serve|start|watch)$'
# a Dart file that serves: it binds a socket, or waits for Ctrl+C (a `.listen` or `.then` there only cleans up)
readonly DART_SERVES='\b(HttpServer|ServerSocket|SecureServerSocket)\.bind(Secure)?\(|\bProcessSignal\.sig[a-z]+\.watch\(\)\.first([^.]|$)'
# a Dart file that waits by the clock, for seconds or minutes: other programs do the work it looks at (dart_waits)
readonly DART_WAITS='\b(sleep|delayed)\([[:space:]]*(const )?Duration\([[:space:]]*(seconds|minutes):'
# a Python file that serves: it makes the call itself. A test or a browser run that hands `server.serve_forever` to a
# thread (no call) does its own work beside the server, so it is a build
readonly PY_SERVES='^[^#]*(\.serve_forever|\buvicorn\.run)\('
readonly PY_SERVERS=" http.server uvicorn "
UV_WORDS=()

# uv_words ARGS...: set UV_WORDS to what `uv run ARGS` runs: ARGS without uv's own options.
uv_words() {
	UV_WORDS=()
	while (($#)); do
		case "$1" in
		--with | --with-editable | --with-requirements | --project | --directory | --python | -p | --extra | \
			--group | --only-group | --package | --env-file | --index | --default-index | -w) shift 2 || return 0 ;;
		-*) shift ;;
		*) UV_WORDS=("$@") && return 0 ;;
		esac
	done
}

# uv_serves ARGS...: true when `uv run ARGS` is a server: `[python] FILE.py` whose FILE serves, or `[[python] -m]`
# and one of PY_SERVERS. A card's own page server held a slot for 139 s at 0 s of CPU (43745dca).
uv_serves() {
	uv_words "$@"
	set -- "${UV_WORDS[@]}"
	(($#)) || return 1
	[[ "$PY_SERVERS" == *" $1 "* ]] && return 0
	if [[ "${1##*/}" =~ ^python[0-9.]*$ ]]; then
		shift
		while [[ "${1:-}" == -* && "$1" != -[mc] && "$1" != - ]]; do
			[[ "$1" == -[XW] ]] && { shift || true; }
			shift || return 1
		done
		[[ "${1:-}" == -m ]] && { [[ "$PY_SERVERS" == *" ${2:-} "* ]] && return 0 || return 1; }
	fi
	[[ "${1:-}" == *.py ]] && grep -qsE "$PY_SERVES" -- "$1"
}

# dart_waits FILE: true for a Dart script that waits by the clock and starts no process itself: it clicks through an
# app that already runs, or polls one. Two such scripts of pacman-yay-gui held a slot for 60 to 117 s at 1 to 2 s of
# CPU, while a real session did the work (828c60c7, 8c708062). A build that it starts through a helper asks for a
# slot of its own. A test file is a build: `dart run` of one runs the tests.
dart_waits() {
	[[ "$1" == *.dart && "$1" != *_test.dart && -f "$1" ]] || return 1
	grep -qzE "$DART_WAITS" -- "$1" && ! grep -qE '\bProcess\.(start|run|runSync)\b' -- "$1"
}

# needs_lock TOOL ARGS...: false for a version/help probe and for a long-running server, which would hold the
# lock for as long as it serves (T2516): `dev`, `serve`, `start`, `preview`, `watch`, `mcp-server`, `attach` (also after
# `run`), a package script `<name>:serve|start|watch` (teatr-pw's `pnpm php:serve` held a slot for over 60 s, 770ecf48),
# a package runner's `[exec|dlx|x] <bin> <one of those>`, `vite` but `vite build|optimize`, `firebase
# emulators:start` and a Firebase emulator jar (`java -jar ~/.cache/firebase/emulators/...`), and `dart [run]
# FILE.dart` when FILE itself binds a server socket, waits for a stop signal (393f9685) or waits by the clock
# (dart_waits), and `uv run` of a Python server (uv_serves). `fvm flutter|dart` is read as the tool it runs.
needs_lock() {
	[[ "${1##*/}" == fvm && "${2:-}" =~ ^(flutter|dart)$ ]] && shift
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
			[[ "$word" == *.dart ]] && grep -qsE "$DART_SERVES" "$word" && return 1
			dart_waits "$word" && return 1
			return 0
		done
		return 0
		;;
	uv)
		[[ "${1:-}" == run ]] && uv_serves "${@:2}" && return 1
		return 0
		;;
	vite) bin=vite ;;
	pnpm | npm | yarn)
		[[ " run exec dlx x " == *" ${1:-} "* ]] && shift
		while [[ "${1:-}" == -* ]]; do shift; done
		[[ " add install i remove rm uninstall update up upgrade link why info view create init " == *" ${1:-} "* ]] &&
			return 0
		bin="${1:-}"
		[[ "$bin" =~ $SCRIPT_SERVES ]] && return 1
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
