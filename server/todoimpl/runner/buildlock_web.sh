#!/bin/bash
# Web jobs (Node only) that take the small lane, the vitest width and flutter's test browser; sourced by buildlock_room.sh
# (DOCS-turns-builds-slots.md). A nested tool in a job holding a slot runs without its own, so a script is small
# only when every command it names is known to be light: when in doubt, it waits. Bash only, no process start.

WEB_DEPTH=4       # most `pnpm run` in `pnpm run` that is followed
WEB_WORKERS=4     # vitest workers when the caller names no width (its default is one per core)
# pnpm's and yarn's own commands: never read as a script name.
readonly WEB_BUILTINS=" add audit bin ci config create dedupe deploy dlx env exec fetch i import info init install\
 licenses link list ln ls outdated pack patch prune publish rb rebuild remove rm root run server setup store\
 un uninstall unlink up update upgrade why workspace workspaces "

# web_scripts FILE: fill the caller's associative array `scripts` from FILE's "scripts"; false when unsure.
web_scripts() {
	local text="" name value
	[[ -f "$1" ]] || return 1
	read -r -d '' -n 100000 text <"$1" || true
	((${#text} < 100000)) || return 1
	local key='"scripts"[[:space:]]*:'
	[[ "$text" =~ $key ]] || return 1
	text="${text#*"${BASH_REMATCH[0]}"}"
	[[ ! "$text" =~ $key ]] || return 1
	local open='^[[:space:]]*\{'
	[[ "$text" =~ $open ]] || return 1
	text="${text#*\{}"
	local entry='^[[:space:]]*"(([^"\\]|\\.)*)"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"[[:space:]]*([,}])'
	while [[ "$text" =~ $entry ]]; do
		name="${BASH_REMATCH[1]}" value="${BASH_REMATCH[3]}"
		[[ -n "$name" ]] || return 1
		scripts["$name"]="${value//\\\"/\"}"
		[[ "${BASH_REMATCH[5]}" == "}" ]] && return 0
		text="${text:${#BASH_REMATCH[0]}}"
	done
	return 1
}

# web_line DIR DEPTH LINE: true when every command of the script LINE, run in DIR, is light.
web_line() {
	local line="${3//&&/;}" segment
	line="${line//||/;}"
	local -a segments words
	local odd='[$`(){}<>|&\]'
	[[ ! "$line" =~ $odd && "$line" != *$'\n'* ]] || return 1
	IFS=';' read -ra segments <<<"$line"
	for segment in "${segments[@]}"; do
		read -ra words <<<"$segment"
		while [[ "${words[0]:-}" =~ ^[A-Za-z_][A-Za-z0-9_]*= && "${words[0]}" != PATH=* ]]; do
			words=("${words[@]:1}")
		done
		((${#words[@]})) || continue
		[[ " ${words[*]} " != *" --browser"* ]] || return 1 # vitest in a real browser
		case "${words[0]}" in
		tsc | vitest | eslint | prettier | stylelint | cp | cat | rm | mkdir | echo) ;;
		astro) [[ "${words[1]:-}" =~ ^(check|build|sync)$ ]] || return 1 ;;
		vite) [[ "${words[1]:-}" == build ]] || return 1 ;;
		pnpm | npm | yarn) web_run "$1" $(($2 + 1)) "${words[@]}" || return 1 ;;
		*) return 1 ;;
		esac
	done
	return 0
}

# web_run DIR DEPTH pnpm|npm|yarn ARGS...: true for `exec astro|vitest|tsc` and for a script (with its pre and
# post script) of DIR's package.json that is light all through. --filter, workspaces and unknown flags are not.
web_run() {
	local dir="$1" depth="$2" pm="${3##*/}" to ran=0
	shift 3
	((depth <= WEB_DEPTH)) || return 1
	while (($#)); do
		case "$1" in
		-C | --dir | --prefix) to="${2:-}" && shift 2 || return 1 ;;
		--dir=* | --prefix=*) to="${1#*=}" && shift ;;
		-s | --silent | --if-present | --color | --no-color) shift && continue ;;
		-*) return 1 ;;
		run)
			((ran)) && break
			ran=1
			shift && continue
			;;
		*) break ;;
		esac
		[[ -n "$to" ]] || return 1
		[[ "$to" == /* ]] && dir="$to" || dir="$dir/$to"
	done
	local name="${1:-}" word
	[[ "$name" =~ ^[A-Za-z0-9_][A-Za-z0-9_:.-]*$ ]] || return 1
	shift
	if ((!ran)); then
		if [[ "$name" == exec ]]; then
			[[ "${1:-}" =~ ^(astro|vitest|tsc)$ && " $* " != *" --browser"* ]]
			return
		fi
		if [[ "$pm" == npm ]]; then
			[[ "$name" == t ]] && name="test"
			[[ "$name" == test ]] || return 1
		else
			[[ "$WEB_BUILTINS" != *" $name "* ]] || return 1
		fi
	fi
	for word in "$@"; do
		[[ "$word" != -- ]] || break
		[[ "$word" != --browser* ]] || return 1
		[[ "$pm" != npm || ! "$word" =~ ^(-w|-C|--workspace|--prefix) ]] || return 1
	done
	local -A scripts=()
	web_scripts "$dir/package.json" || return 1
	[[ -n "${scripts[$name]+set}" ]] || return 1
	for word in "pre$name" "$name" "post$name"; do
		[[ -z "${scripts[$word]+set}" ]] || web_line "$dir" "$depth" "${scripts[$word]}" || return 1
	done
}

# web_width TOOL ARGS...: give a web job WEB_WORKERS vitest workers unless the caller named a width. Vitest
# reads VITEST_MAX_WORKERS in every run below, also one a script starts.
web_width() {
	[[ "${1##*/}" =~ ^(pnpm|npm|yarn|vitest)$ && " $* " != *" --maxWorkers"* ]] || return 0
	export VITEST_MAX_WORKERS="${VITEST_MAX_WORKERS:-$WEB_WORKERS}"
}

# test_browser ARGS...: name a real browser for `flutter test --platform chrome`. Flutter starts `google-chrome`,
# which on kuhy's PC is only his launch script (it logs, and needs a browser this PC lacks): it ended with 127,
# flutter hung, and the run held a slot for 204 s (8fa2e08f). It also hides the line flutter waits for on stderr.
test_browser() {
	[[ " $* " =~ \ --platform[=\ ]chrome\  && -z "${CHROME_EXECUTABLE:-}" ]] || return 0
	local browser
	for browser in ${TODOIMPL_TEST_BROWSERS:-/usr/bin/google-chrome-stable /usr/bin/chromium}; do
		[[ ! -x "$browser" ]] || {
			export CHROME_EXECUTABLE="$browser"
			return 0
		}
	done
}
