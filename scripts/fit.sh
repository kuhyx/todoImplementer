#!/bin/bash
# ============================================================================
# fit.sh [-t SECONDS] -- COMMAND...: the tests of a commit or push, for the few
# seconds a gate may take. The night run has them all.
#
# Thin delegate to kuhyx/utils gate_cap/fit.sh, which says how the time box
# works. Where utils is missing (a bare clone) the command has no time limit.
# ============================================================================
set -euo pipefail

readonly SHARED_FIT="${UTILS_ROOT:-$HOME/src/utils}/gate_cap/fit.sh"
if [[ -x "$SHARED_FIT" ]]; then exec "$SHARED_FIT" "$@"; fi
if [[ "${1:-}" == -t ]]; then shift 2; fi
shift # the --
exec "$@"
