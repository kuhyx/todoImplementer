#!/usr/bin/env bash
# Builds the PC page: the Flutter app for the web, into app/build/web, where the server serves it from.
# Usage: scripts/build_page.sh. Needs: flutter (DOCS-native-app.md, "PC page").
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../app"

# The compile needs the git-ignored Firebase identifiers, which the page itself never uses: a new worktree gets
# them from ~/.config, a machine without that file gets empty ones.
if [[ ! -f lib/config/firebase_local.dart ]]; then
	args=()
	[[ -f "${HOME}/.config/crdt-sync/firebase.json" ]] || args=(--placeholder)
	dart run tool/write_firebase_config.dart "${args[@]}"
fi

# canvaskit comes from this server, not from Google's CDN: the page also opens with no internet.
flutter build web --release --no-web-resources-cdn --no-wasm-dry-run
