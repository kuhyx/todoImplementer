#!/bin/bash
# Print the `make fast` gate as separate commands, one per line, each under 60 s (T2676). The no-limit runner
# runs this CLAUDE.md `gate-steps` bullet and then each line as its own 60 s step: `make fast` as one step was cut
# at 60 s whenever a change reached many tests (perf.slowstep, slow-nolimit-gate, 4x from 2026-11-28).
# The steps are the ones a board session runs one per call (T2485, T2659): each marks the tree it passed on, so
# together they count as a green `make fast` for the pre-commit hook. The pick is `make fast-chunk N=k` for every
# chunk plus `make fast-finish`; a whole-suite pick (exit 3) is every `make test-shard` plus `make test-cov`.
# Every line on stdout is a command: the helpers' stderr is dropped, and a failure exits non-zero.
#
# `gate_steps.sh --run` runs those commands instead, GATE_JOBS (3, the build slots) side by side and the last one
# after all the others: one after another the chunks mostly wait on processes (21b9c44a, 2026-12-23). One line per
# step; a step that failed prints the end of its log, and the exit code is non-zero.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ${1:-} == --one ]]; then
	log=$(mktemp "${TMPDIR:-/tmp}/todoimpl-gate-step.XXXXXX")
	trap 'rm -f "$log"' EXIT
	start=$SECONDS
	if bash -c "$2" >"$log" 2>&1 </dev/null; then
		echo "ok $((SECONDS - start)) s: $2"
		exit 0
	fi
	printf 'FAILED %s s: %s\n%s\n' "$((SECONDS - start))" "$2" "$(tail -n 40 "$log")"
	exit 1
elif [[ ${1:-} == --run ]]; then
	steps=$(bash scripts/gate_steps.sh)
	start=$SECONDS
	sed '$d' <<<"$steps" | xargs -d '\n' -P "${GATE_JOBS:-3}" -I{} bash scripts/gate_steps.sh --one {}
	bash scripts/gate_steps.sh --one "$(tail -n 1 <<<"$steps")"
	echo "gate green in $((SECONDS - start)) s"
	exit 0
fi
k=$(python3 scripts/fast_stamp.py key 2>/dev/null)
rc=0
n=$(python3 scripts/fast_affected.py chunks "$k" 2>/dev/null) || rc=$?
printf '%s\n' "make private" "make md" "make web-build"
parts=$(sed -n 's/^APP_SHARDS ?= *\([0-9][0-9]*\).*/\1/p' Makefile)
for i in $(seq 1 "$parts"); do echo "make web-test-part PART=$i"; done
if [[ $rc -eq 3 ]]; then
	shards=$(sed -n 's/^SHARDS ?= *\([0-9][0-9]*\).*/\1/p' Makefile)
	d="${TMPDIR:-/tmp}/todoimpl-gate-$k"
	for s in $(seq 1 "$shards"); do echo "make test-shard SHARD=$s COV_DIR=$d"; done
	echo "make test-cov COV_DIR=$d"
elif [[ $rc -ne 0 ]]; then
	echo "gate_steps: scripts/fast_affected.py chunks exited $rc: $n"
	exit "$rc"
else
	for i in $(seq 1 "$n"); do echo "make fast-chunk N=$i"; done
	echo "make fast-finish"
fi
