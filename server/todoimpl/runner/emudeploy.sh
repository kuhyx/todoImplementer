#!/bin/bash
# Run a repo's deploy on an emulator because the Pixel is unreachable (T2635, DOCS-errors-phone.md, "No Pixel: the
# emulator"). Usage: emudeploy.sh <deploy command>. This boots an emulator of its own (EMULATOR_HOLDER, waiting
# in emulator_run.sh's queue), runs the command with ADB_SERIAL and adb's own ANDROID_SERIAL set to that emulator
# and TODOIMPL_DEPLOY_TARGET set to emulator, then stops the emulator. The command's own exit code is passed on.
# 31 means no emulator came up.
set -uo pipefail

readonly EMU="${TODOIMPL_EMULATOR:-$HOME/.claude/scripts/emulator_run.sh}"
readonly BOOT_SECS="${TODOIMPL_EMU_BOOT_SECS:-600}" # the queue and the boot together
readonly NO_EMULATOR=31
export EMULATOR_HOLDER="${EMULATOR_HOLDER:-todoimpl-emudeploy-$$}"

[[ $# -eq 1 && -n "$1" ]] || { echo "usage: emudeploy.sh <deploy command>" >&2; exit 2; }
[[ -x "$EMU" ]] || { echo "emudeploy: no emulator script at $EMU" >&2; exit "$NO_EMULATOR"; }

deadline=$((SECONDS + BOOT_SECS))
"$EMU" boot
rc=$?
while ((rc != 0)); do
	if ((rc != 51 && rc != 75)) || ((SECONDS >= deadline)); then
		echo "emudeploy: no emulator came up (emulator_run.sh exit $rc)" >&2
		"$EMU" stop >/dev/null 2>&1
		exit "$NO_EMULATOR"
	fi
	if ((rc == 51)); then # booting: wait on it; 75: still queued, keep the ticket
		"$EMU" wait
	else
		sleep 5
		"$EMU" boot
	fi
	rc=$?
done
trap '"$EMU" stop >/dev/null 2>&1' EXIT
serial="$("$EMU" serial)" || { echo "emudeploy: emulator has no serial" >&2; exit "$NO_EMULATOR"; }
echo "emudeploy: the Pixel is unreachable, deploying to $serial"
ADB_SERIAL="$serial" ANDROID_SERIAL="$serial" PHONE_DEPLOY_ABI="${PHONE_DEPLOY_ABI:-android-arm64,android-x64}" \
	TODOIMPL_DEPLOY_TARGET=emulator bash -c "$1"
rc=$?
((rc == 0)) && echo "emudeploy: deployed to $serial"
exit "$rc"
