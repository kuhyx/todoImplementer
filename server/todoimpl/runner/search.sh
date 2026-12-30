# Sourced by a session's shell before each command, after Claude Code's own `find` and `grep` (search.py).
# A search from a wide folder goes to search.py; every other one runs as before, with no new process.
# Set each time: a session inside a session would write into the output of the outer one.
TODOIMPL_ERR=$(readlink /proc/$$/fd/2 2>/dev/null) || TODOIMPL_ERR=
export TODOIMPL_ERR
. "@SDK@"
export BASH_ENV="${BASH_ENV:-@SDK@}"
_ti_wide() {
	local arg
	for arg in "$@"; do
		case "$arg" in
		-*) continue ;;
		/*) ;;
		.) arg=$PWD ;;
		*) arg=$PWD/${arg#./} ;;
		esac
		case "${arg%/}" in
		"" | /home | /var | "$HOME" | "$HOME"/src | "$HOME"/.cache | "$HOME"/.cache/todoImplementer | "$HOME"/.claude | "$HOME"/.claude/projects | "$HOME"/.local | "$HOME"/.local/share) return 0 ;;
		esac
	done
	return 1
}
for _ti_tool in find grep; do
	typeset -f "_ti_$_ti_tool" >/dev/null 2>&1 && continue # sourced twice
	if typeset -f "$_ti_tool" >/dev/null 2>&1; then
		eval "_ti_$(typeset -f "$_ti_tool")"
	else
		eval "_ti_$_ti_tool() { command $_ti_tool \"\$@\"; }"
	fi
done
unset _ti_tool
find() { if _ti_wide "$@"; then /usr/bin/python3 -S -s @SEARCH@ find "$@"; else _ti_find "$@"; fi; }
grep() { if _ti_wide "$@"; then /usr/bin/python3 -S -s @SEARCH@ grep "$@"; else _ti_grep "$@"; fi; }
# `timeout 250 grep -r x .` runs the program, not the function.
timeout() {
	local n=0 arg tool=
	for arg in "$@"; do
		n=$((n + 1))
		case "$arg" in
		find | */bin/find) tool=find && break ;;
		grep | */bin/grep) tool=grep && break ;;
		-* | [0-9]*) ;;
		*) break ;;
		esac
	done
	if [ -n "$tool" ] && _ti_wide "${@:$((n + 1))}"; then
		command timeout "${@:1:$((n - 1))}" /usr/bin/python3 -S -s @SEARCH@ "$tool" "${@:$((n + 1))}"
	else
		command timeout "$@"
	fi
}
