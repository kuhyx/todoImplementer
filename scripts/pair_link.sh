#!/bin/bash
# Print a one-time link that pairs one browser with the board over the public address (DOCS-phone.md).
# Run it on the PC that runs the board; open the link in the other browser (a laptop's or a phone's) within 5 minutes.
#
#   scripts/pair_link.sh
#
# Whoever opens the link first gets the whole board: give it to nobody else.
# Env: TODOIMPL_APP_PORT (default 8786). Needs: curl, jq.
set -euo pipefail

# shellcheck source=deploy/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/../deploy/lib.sh"

readonly ORIGIN="http://127.0.0.1:${APP_PORT}"

main() {
	local page token
	page="$(curl -fsS --max-time 10 "${ORIGIN}/")" || die "no board on ${ORIGIN}: run this on the PC that runs it"
	token="$(sed -nE 's/.*<meta name="todoimpl-csrf" content="([^"]*)".*/\1/p' <<<"$page" | head -n 1)"
	[[ -n "$token" ]] || die "the page on ${ORIGIN} carries no token: is it the board?"
	# The header goes in on stdin: an argument shows in the process list.
	curl -fsS --max-time 10 -X POST -H "Origin: ${ORIGIN}" -H @- "${ORIGIN}/api/pair" \
		<<<"X-Todoimpl-Token: ${token}" | jq -er .url || die "the board gave no pairing link"
}

main "$@"
