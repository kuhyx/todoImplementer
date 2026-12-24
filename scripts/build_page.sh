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

# Each big file gets a packed copy the server sends as it is (3.5 MB of script are 0.8 MB on the wire).
python=../.venv/bin/python
[[ -x $python ]] || python=python3
pack() {
	"$python" ../scripts/pack_page.py build/web || echo "build_page.sh: not packed: the server packs while it answers"
}
# The app's files are kept as a release: a browser holds it for good and gets the next one as a difference.
release() {
	"$python" ../scripts/release_page.py build/web || echo "build_page.sh: no release: browsers ask for each file"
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
	release
	exit 0
fi
# A page any checkout here built from these files is taken as it is: a card's gate builds it in the worktree, and
# the deploy after the landing stood behind 42 builds to build it again (556f758b-0, 2026-12-24).
store="${PAGE_STORE:-${XDG_CACHE_HOME:-$HOME/.cache}/todoImplementer/pages}"
kept="$store/${key%% *}"
if [[ -z "${FORCE:-}" && -f "$kept/main.dart.js" ]]; then
	rm -rf build/web.new
	mkdir -p build
	cp -a --reflink=auto "$kept" build/web.new
	rm -rf build/web
	mv -T build/web.new build/web
	touch "$kept"
	echo "build_page.sh: took the page another checkout built from these files"
	release
	exit 0
fi

# keep: store this page for the other checkouts, whole or not at all; the newest five stay.
keep() {
	local new="$store/.new.$$"
	if ! { mkdir -p "$store" && cp -a --reflink=auto build/web "$new" && touch "$new" && rm -rf "$kept" && mv -T "$new" "$kept"; }; then
		rm -rf "$new"
		return 1
	fi
	find "$store" -mindepth 1 -maxdepth 1 -printf '%T@ %p\0' | sort -zrn | tail -zn +6 | cut -zd' ' -f2- | xargs -0r rm -rf --
}
rm -f "$stamp"
start=$EPOCHSECONDS

# canvaskit comes from this server, not from Google's CDN: the page also opens with no internet.
# PAGE_CAP: the gate's slot and cap (Makefile), around this build only: the lock is never held for a whole script.
read -ra cap <<<"${PAGE_CAP:-env}"
"${cap[@]}" flutter build web --release --no-web-resources-cdn --no-wasm-dry-run
# Only a page this build wrote is stamped, and only when its files are still those of the key: the build stands in
# the queue for minutes, and a pull meanwhile gave the new page the old files' key (556f758b-0, 2026-12-24).
if (($(stat -c %Y build/web/main.dart.js 2>/dev/null || echo 0) >= start)); then
	if [[ "$(inputs | sha256sum)" == "$key" ]]; then
		printf '%s\n' "$key" >"$stamp"
		pack
		keep || echo "build_page.sh: not kept for the other checkouts"
	else
		pack
		echo "build_page.sh: app/ changed while this build waited or ran: the next run builds it again"
	fi
	release
fi
