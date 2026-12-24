#!/usr/bin/env bash
# Builds the PC page: the Flutter app for the web, into app/build/web, where the server serves it from.
# Usage: [FORCE=1] [PAGE_CAP="<prefix>"] scripts/build_page.sh. Needs: flutter (DOCS-native-app.md, "PC page").
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../app"

# The compile needs the git-ignored Firebase identifiers, which the page itself never uses: a new worktree gets
# them from ~/.config, a machine without that file gets empty ones.
if [[ ! -f lib/config/firebase_local.dart ]]; then
	args=()
	[[ -f "${HOME}/.config/crdt-sync/firebase.json" ]] || args=(--placeholder)
	dart run tool/write_firebase_config.dart "${args[@]}"
fi

# Each big file gets a zstd copy the server sends as it is (3.5 MB of script are 0.9 MB on the wire).
pack() {
	local python=../.venv/bin/python
	[[ -x $python ]] || python=python3
	"$python" ../scripts/pack_page.py build/web || echo "build_page.sh: not packed: the server packs while it answers"
}

# A page already built from these very files stays: a deploy that changes only the server takes no build slot
# (21b9c44a-0, 2026-12-24: such a deploy stood behind 17 other builds). FORCE=1 builds anyway.
stamp=build/web/.built-from
inputs() {
	dart --version 2>&1
	git ls-files -z --cached --others --exclude-standard -- . ':!test' ':!android' ':!integration_test' |
		xargs -0 sha256sum lib/config/firebase_local.dart 2>/dev/null || true # a deleted file has no sum
}
key="$(inputs | sha256sum)"
if [[ -z "${FORCE:-}" && -f build/web/main.dart.js && "$(cat "$stamp" 2>/dev/null)" == "$key" ]]; then
	echo "build_page.sh: app/ is as the last page build had it: nothing to build"
	pack
	exit 0
fi
rm -f "$stamp"
start=$EPOCHSECONDS

# canvaskit comes from this server, not from Google's CDN: the page also opens with no internet.
# PAGE_CAP: the gate's slot and cap (Makefile), around this build only: the lock is never held for a whole script.
read -ra cap <<<"${PAGE_CAP:-env}"
"${cap[@]}" flutter build web --release --no-web-resources-cdn --no-wasm-dry-run
# Only a page this build wrote is stamped.
if (($(stat -c %Y build/web/main.dart.js 2>/dev/null || echo 0) >= start)); then
	printf '%s\n' "$key" >"$stamp"
	pack
fi
