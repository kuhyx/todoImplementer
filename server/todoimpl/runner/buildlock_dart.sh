#!/bin/bash
# Dart and Flutter jobs that take the small lane; sourced by buildlock_room.sh (DOCS-turns-builds-slots.md). Bash only.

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
