#!/bin/bash
# Which command needs a build slot: a server or a version probe does not. Sourced by buildlock.sh, tests in
# tests/runner/test_t2516_buildlock_servers.py. Bash only.

readonly SERVES=" dev serve start preview watch mcp-server attach "
# a Dart file that serves: it binds a socket, or waits for Ctrl+C (a `.listen` or `.then` there only cleans up)
readonly DART_SERVES='\b(HttpServer|ServerSocket|SecureServerSocket)\.bind(Secure)?\(|\bProcessSignal\.sig[a-z]+\.watch\(\)\.first([^.]|$)'

# needs_lock TOOL ARGS...: false for a version/help probe and for a long-running server, which would hold the
# lock for as long as it serves (T2516): `dev`, `serve`, `start`, `preview`, `watch`, `mcp-server`, `attach` (also after
# `run`), a package runner's `[exec|dlx|x] <bin> <one of those>`, `vite` but `vite build|optimize`, `firebase
# emulators:start` and a Firebase emulator jar (`java -jar ~/.cache/firebase/emulators/...`), and `dart [run]
# FILE.dart` when FILE itself binds a server socket or waits for a stop signal (393f9685). `fvm
# flutter|dart` is read as the tool it runs.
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
