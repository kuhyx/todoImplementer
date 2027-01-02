#!/bin/bash
# Builds the Dart programs of packages/ into ~/.local/lib/todoimplementer/<package>/bundle. A package that did
# not change since its build, as the packages beside it that it uses, is left alone. The old build stays in use
# until the new one is whole.
# Exit 75: the build queue is full; run the same command again.
set -euo pipefail

REPO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
readonly REPO
readonly LIB="${TODOIMPL_PACKAGES:-$HOME/.local/lib/todoimplementer}"

# build PACKAGE PROGRAM... (bin/PROGRAM.dart; all of them share one bundle)
build() {
	local package="$1" program sources out="$LIB/$1" new old
	shift
	sources="$(cd "$REPO/packages/$package" && {
		dart --version
		echo "$@"
		# shellcheck disable=SC2046 # names of our own packages: no spaces
		find bin lib pubspec.yaml pubspec.lock $(sed -nE 's|^ +path: (\.\./[a-z_]+)$|\1/lib|p' pubspec.yaml) \
			-type f -print0 | sort -z | xargs -0 sha256sum
	} 2>&1 | sha256sum)"
	if [[ -f "$out/sources" && "$(<"$out/sources")" == "$sources" ]]; then
		echo "build_packages: $package did not change"
		return 0
	fi
	mkdir -p "$LIB"
	new="$(mktemp -d -p "$LIB" ".$package-XXXXXX")"
	old="$new.old"
	# shellcheck disable=SC2064 # the folder of now
	trap "rm -rf '$new' '$old'" EXIT
	for program; do
		(cd "$REPO/packages/$package" && dart build cli -t "bin/$program.dart" -o "$new/out") || exit $?
		[[ -x "$new/out/bundle/bin/$program" ]] || { echo "build_packages: no $program" >&2; exit 1; }
		mkdir -p "$new/bundle"
		cp -a "$new/out/bundle/." "$new/bundle/"
		rm -rf "$new/out"
	done
	printf '%s\n' "$sources" >"$new/sources"
	chmod 755 "$new"
	[[ ! -e "$out" ]] || mv "$out" "$old"
	mv "$new" "$out"
	rm -rf "$old"
	echo "build_packages: $package is new"
}

build token_store token_ingest token_api token_check token_audit
build run_hooks run_hook
build run_hosts run_host turn_host
build board close_tickets errors_tick nolimit_nightly nolimit_tick \
  watch_builds
build phone_relay relay_worker
build session_tools wide_search flutter_run
