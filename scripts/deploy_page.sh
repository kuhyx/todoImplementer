#!/bin/bash
# The PC page's part of a deploy, sourced by deploy.sh (needs its step, die, REPO_DIR).
#
# A page build that finds no free slot goes on in the queue as its own unit, todoimpl-page, and the deploy ends with
# the server live: the server reads the page from disk, so it needs nothing more. Before, the caller had to run the
# deploy again until its turn came, and one whose session ended lost the page (556f758b-0, 2026-12-24).
#   journalctl --user -u todoimpl-page       (a build that failed is in `systemctl --user --failed`)
set -euo pipefail

readonly PAGE_UNIT=todoimpl-page.service
readonly PAGE_TRY=5 # s the deploy itself waits for a free build slot
# The page goes before every waiting build: one build shows kuhy every card's landed work, and it stood behind 58
# test runs, over an hour, while the board showed the page of 75 min before (2026-12-24: "never wait on anything").
readonly PAGE_FIRST=TODOIMPL_BUILD_FIRST=1

# build_page: exit 75 = the build queue is full and this build keeps its place (buildlock_queue.sh, `park`).
build_page() {
	step "page build (flutter web)"
	command -v flutter >/dev/null || die "flutter is not on PATH: the page is a Flutter web build"
	if systemctl --user is-active --quiet "$PAGE_UNIT"; then
		step "${PAGE_UNIT} is building it from this checkout"
		return 0
	fi
	# Only a card's call has a cap; without one it waits here for its turn, as in kuhy's own terminal.
	env "$PAGE_FIRST" TODOIMPL_BUILD_CAP="${TODOIMPL_BUILD_CAP:+$PAGE_TRY}" "${REPO_DIR}/scripts/build_page.sh"
}

# queue_page: the queued build goes on in its own unit, in the same queue (the caller's PATH has the shims, the
# card's name takes its parked place back) and under the side jobs' caps. No BUILD_CAP: nobody runs it again. The
# second run does nothing unless a pull changed the files while the first one waited.
queue_page() {
	local -a card=()
	[[ -n "${TODOIMPL_BUILD_CARD:-}" ]] && card=(--setenv=TODOIMPL_BUILD_CARD)
	systemctl --user reset-failed "$PAGE_UNIT" 2>/dev/null || true
	# shellcheck disable=SC2016 # $0 is the unit's own
	systemd-run --user --quiet --unit="${PAGE_UNIT%.service}" --slice=todoimpl-side.slice \
		--description="todoImplementer: the PC page's build" --setenv=PATH --setenv="$PAGE_FIRST" "${card[@]}" \
		bash -c '"$0" && "$0"' "${REPO_DIR}/scripts/build_page.sh"
}
