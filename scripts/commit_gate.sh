#!/bin/bash
# ============================================================================
# The commit hook: at most 10 s, also on a small laptop (kuhy, 2026-12-24).
# A tree `make fast` already passed is done. Any other: the private scan and the
# markdown names always finish, then the Python tests of the change get the
# seconds that are left (scripts/fit.sh). The night run has every test, the
# app's tests and the web build (CLAUDE.md `nightly`, DOCS-nolimit.md):
# one flutter command alone takes longer than a commit may.
# ============================================================================
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
if python3 scripts/fast_stamp.py check; then exit 0; fi
make --no-print-directory -j2 -O private md
scripts/fit.sh -- scripts/test_changed.sh
