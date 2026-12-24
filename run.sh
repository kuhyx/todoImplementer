#!/bin/bash
# One command: deploy (scripts/deploy.sh) and open the page. Aborts on any failed step, so the browser only
# opens on a live server that runs this checkout's code. When the other PC runs the board (failover,
# DOCS-resilience.md "One PC runs the board"), it opens the public page, which that PC serves.
#
#   ./run.sh
#
# Env: TODOIMPL_APP_PORT (default 8786), TODOIMPL_URL (page to open); the rest is deploy.sh's.
set -euo pipefail

# shellcheck source=deploy/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/deploy/lib.sh"

bash "${REPO_DIR}/scripts/deploy.sh"
url="http://127.0.0.1:${APP_PORT}/"
if other_pc_runs_board; then
	url="https://${PUBLIC_HOST}/"
	echo "run.sh: the board runs on the other PC, not here"
	echo "run.sh: if the page says \"unauthorized\", pair this browser once: on the other PC run"
	echo "run.sh:   git -C ~/src/todoImplementer pull --ff-only && ~/src/todoImplementer/scripts/pair_link.sh"
	echo "run.sh: and open the link it prints in this browser within 5 minutes"
fi
url="${TODOIMPL_URL:-$url}"
echo "run.sh: opening ${url}"
# Detached and silenced: a freshly launched browser would otherwise hold this terminal and flood it.
setsid -f xdg-open "$url" </dev/null >/dev/null 2>&1
