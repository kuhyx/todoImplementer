# Sourced by a session's shell (search.sh) and by each bash script it starts (BASH_ENV). Bash and zsh.
# A script that puts a Flutter SDK in front of the shims (`PATH=~/sdk/fvm/versions/3.50.4/bin:$PATH`) skipped the
# build queue: on 2026-12-30 four `flutter test` of one card ran at once without a slot, and with no folder in RAM
# they wrote 25 GB to the drive in ten minutes (86319f68-0). A function goes before PATH, so such a call reaches
# the shim too; buildlock.sh then runs the first real tool on PATH, which is that SDK. Any other `flutter` on PATH, as
# the stub of a test, runs as before.
# Only a command or script that names an SDK gets the functions: with one, `command -v flutter` gives no path, and
# todo's build_desktop.sh reads the SDK's folder from it.
_ti_sdk() {
	local real
	if [ -n "${ZSH_VERSION:-}" ]; then real=$(whence -p "$1"); else real=$(type -P "$1"); fi || real=
	if [ -d "${real%/*}/cache/dart-sdk" ] && [ -x "@SHIMS@/$1" ]; then
		"@SHIMS@/$1" "${@:2}"
	else
		command "$@"
	fi
}
_ti_text=${ZSH_EXECUTION_STRING:-}${BASH_EXECUTION_STRING:-}
if [ -z "$_ti_text" ] && [ -f "$0" ] && [ -r "$0" ]; then
	IFS= read -r -d '' -n 20000 _ti_text <"$0" || : # the script itself, with no new process
fi
case "$_ti_text" in
*fvm/* | *flutter*/bin*)
	flutter() { _ti_sdk flutter "$@"; }
	dart() { _ti_sdk dart "$@"; }
	;;
esac
unset _ti_text
