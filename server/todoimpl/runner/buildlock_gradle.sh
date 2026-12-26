#!/bin/bash
# The Gradle flags of a build whose caller has none, or old ones; sourced by buildlock.sh. Bash only.

readonly GRADLE_NOW=@GRADLE@ # filled in by buildlock.py from TUNING
readonly GRADLE_OLD="${GRADLE_NOW%%jvmargs=*}jvmargs=" # what the board set before, up to the heap (gradle_flags)

# gradle_flags TOOL ARGS...: export the tuned GRADLE_OPTS, unless the caller chose flags of its own. A card opened
# before a deploy has the flags of its start: 69 s for a 42 s build (9b61aed5). An app store release, in a unit of
# its own, has none: 340 s of CPU, not 142 (b146b6a9). `gradlew` reads GRADLE_OPTS before its java comes here, so
# that java call gets the flags as arguments (in ARGS, which tune has set).
gradle_flags() {
	case "${GRADLE_OPTS:-}" in
	"" | "$GRADLE_OLD-Xmx3g" | "$GRADLE_OLD"'"-Xmx3g -XX:+UseSerialGC -XX:TieredStopAtLevel=1 -XX:ReservedCodeCacheSize=256m"') ;;
	*) return 0 ;;
	esac
	export GRADLE_OPTS="$GRADLE_NOW"
	[[ "${1##*/}" == java && " $* " == *" -Dorg.gradle.appname="* && " $* " != *" -Dorg.gradle.jvmargs="* ]] || return 0
	local -a flags
	eval "flags=($GRADLE_NOW)" # it quotes the heap flags, as `gradlew` expects
	ARGS=("${ARGS[0]}" "${flags[@]}" "${ARGS[@]:1}")
}
