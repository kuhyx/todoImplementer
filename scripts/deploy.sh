#!/bin/bash
# Deploy this checkout to the live todoImplementer user unit: tools, build, install unit, restart, verify.
# Safe at any time: claude turns are their own systemd units and the new server adopts them
# (DOCS-spec-selfheal.md, "Turns outlive the server"), so running sessions are not touched. Never opens a
# browser (run.sh does).
#
#   scripts/deploy.sh [--restart]
#
# The board restarts only when something the running server holds changed (T2513): /version not on HEAD, the
# board unit not active, the preview unit active, or an installed unit file that differs from deploy/. Otherwise
# the tools, build and venvs still run and /version is still checked, but a resumed Ship that runs this again
# no longer cuts itself off. `--restart` or DEPLOY_RESTART=1 forces the restart.
#
# A page build that finds no free slot goes on in the queue as its own unit (deploy_page.sh).
# Exit 75: that unit did not start, so nothing builds the page: run the same command again.
#
# On the PC that does not run the board now (failover, DOCS-resilience.md "One PC runs the board"), everything is built and
# installed and nothing is started, `--restart` included: only failover.py starts the board there.
#
# Env: TODOIMPL_APP_PORT (default 8786), TODOIMPL_BUILD_ID (stamps the web build only),
#      RUN_WAIT_TRIES (default 240) x RUN_WAIT_INTERVAL (default 0.5 s) bound the wait for /version: the
#      server takes ~30 s to start, and a deploy that gives up on it restarts it again on resume (T2044).
# Needs: pacman + sudo (only when uv or jq is on neither PATH nor a per-user bin dir), systemctl --user, curl, git.
# Success means /version reports `git rev-parse --short HEAD` of this checkout: the server computes that
# itself at start (http/main.py), so TODOIMPL_BUILD_ID is not what /version says.
set -euo pipefail

# shellcheck source=deploy/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/../deploy/lib.sh"
# shellcheck source=scripts/deploy_page.sh
source "$(dirname "${BASH_SOURCE[0]}")/deploy_page.sh"

readonly UNIT=todoimplementer.service
readonly PREVIEW_UNIT=todoimplementer-preview.service
# The cap every board unit runs under (deploy/todoimpl.slice, T1982).
readonly SLICE=todoimpl.slice
readonly WAIT_TRIES="${RUN_WAIT_TRIES:-240}"
readonly WAIT_INTERVAL="${RUN_WAIT_INTERVAL:-0.5}"
readonly QUEUED=75 # what a build ends with when it still stands in the build queue
# The unit files install_units installs (keep in step with it), relative to deploy/ and the unit dir.
readonly TMUX_UNIT="todoimpl-tmux.service"
readonly UNIT_FILES=("$UNIT" "$SLICE" "todoimpl-side.slice" "todoimpl-.slice.d/50-card-cap.conf"
	"tmux-spawn-.scope.d/50-oom.conf" "$TMUX_UNIT")

step() {
	echo "deploy.sh: $*"
}

# add_user_bin_dirs: a systemd-run or cron environment lacks the per-user install dirs (uv lives in
# ~/.local/bin), so a tool there looked missing and got pacman-installed. Appended, so system tools and test
# stubs earlier on PATH still win.
add_user_bin_dirs() {
	local dir
	for dir in "${HOME}/.local/bin" "${HOME}/.cargo/bin"; do
		[[ -d "$dir" && ":${PATH}:" != *":${dir}:"* ]] && PATH="${PATH}:${dir}"
	done
	export PATH
	return 0
}

# ensure_tools <tool>...: pacman-install only the tools that are missing.
ensure_tools() {
	local -a missing=()
	local tool
	for tool in "$@"; do
		command -v "$tool" >/dev/null || missing+=("$tool")
	done
	((${#missing[@]})) || return 0
	step "installing ${missing[*]}"
	sudo pacman -S --needed --noconfirm "${missing[@]}"
	for tool in "${missing[@]}"; do
		command -v "$tool" >/dev/null || die "$tool still missing after pacman"
	done
}

head_build() {
	git -C "$REPO_DIR" rev-parse --short HEAD
}

build_toolchain() {
	local python_version
	python_version="$(<"${REPO_DIR}/.python-version")"
	step "python ${python_version}"
	uv python install "$python_version"
	step "uv sync"
	(cd "$REPO_DIR" && uv sync --frozen)
}

# pip_install_changed VENV SPEC ARGS...: `uv pip install ARGS` into VENV, unless the last install there had the same
# SPEC file and ARGS. Even with nothing to do, uv takes a build slot and reads the whole venv: 0.5-10 s, and 63 s
# while other cards kept the disk busy (b4ea6b6c).
# In a terminal uv shows its progress: the SDK is a 140 MB download, and a silent one looked like a hang.
pip_install_changed() {
	local venv="$1" spec="$2" stamp want
	local -a quiet=(--quiet)
	[[ -t 2 ]] && quiet=()
	shift 2
	stamp="${venv}/.installed"
	want="$(sha256sum <"$spec") $*"
	[[ -f "$stamp" && "$(<"$stamp")" == "$want" ]] && return 0
	rm -f "$stamp"
	uv pip install "${quiet[@]}" --python "${venv}/bin/python" "$@" || die "uv pip install into ${venv} failed"
	mkdir -p "$venv"
	printf '%s\n' "$want" >"$stamp"
}

# ensure_sdk_venv: the Claude Agent SDK lives in its own venv (credit turns only), exact-pinned in
# deploy/requirements-sdk.txt; the server itself stays stdlib-only. Idempotent: the venv is created once.
ensure_sdk_venv() {
	local venv="${TODOIMPL_SDK_VENV:-${HOME}/.local/share/todoImplementer/sdk-venv}"
	step "agent sdk venv ${venv}"
	if [[ ! -x "${venv}/bin/python" ]]; then
		uv venv --quiet --python "$(<"${REPO_DIR}/.python-version")" "$venv"
	fi
	pip_install_changed "$venv" "${DEPLOY_DIR}/requirements-sdk.txt" -r "${DEPLOY_DIR}/requirements-sdk.txt"
}

# ensure_peer_mcp: the `peer` MCP server's venv (mcp/, editable, so a pull updates it) for
# the sessions; it is registered once in ~/.claude.json (DOCS-peer.md).
ensure_peer_mcp() {
	local venv="${HOME}/.venvs/todoimpl-mcp"
	step "peer mcp venv ${venv}"
	if [[ ! -x "${venv}/bin/python" ]]; then
		uv venv --quiet --python "$(<"${REPO_DIR}/.python-version")" "$venv"
	fi
	pip_install_changed "$venv" "${REPO_DIR}/mcp/pyproject.toml" -e "${REPO_DIR}/mcp"
	if jq -e '.mcpServers.peer' "${HOME}/.claude.json" >/dev/null 2>&1; then
		return 0
	fi
	claude mcp add --scope user peer -- "${venv}/bin/python" -m todoimpl_mcp.peer_server >/dev/null 2>&1 ||
		step "peer mcp not registered: run claude mcp add --scope user peer -- ${venv}/bin/python -m todoimpl_mcp.peer_server"
}

install_units() {
	step "installing ${UNIT} and ${SLICE}"
	install_unit "$UNIT"
	install_unit "$SLICE"
	install_unit "todoimpl-.slice.d/50-card-cap.conf" # each card's own cap (T2400)
	install_unit "tmux-spawn-.scope.d/50-oom.conf" # a killed build does not end its session (DOCS-term-reboot.md)
	install_unit "todoimpl-side.slice" # session side jobs with no --slice (sliceshim.sh)
	install_unit "$TMUX_UNIT" # the card sessions' tmux server (DOCS-term.md)
	systemctl --user daemon-reload
}

restart_server() {
	install_units
	# The transient preview unit holds the port the real unit needs.
	if systemctl --user is-active --quiet "$PREVIEW_UNIT"; then
		step "stopping ${PREVIEW_UNIT}"
		systemctl --user stop "$PREVIEW_UNIT"
	fi
	systemctl --user enable --now "$UNIT"
	# The card sessions' tmux server: started once, never restarted (that would end every session).
	systemctl --user enable --now "$TMUX_UNIT"
	# restart: an already-active unit must pick up the fresh build.
	systemctl --user restart "$UNIT"
}

# queue_packages: token-ingest.service and nolimit-nightly.service start Dart programs (scripts/token_ingest.sh,
# scripts/nolimit_nightly.sh). They are built beside the deploy and behind the other builds: until they are
# there, the services run the Python versions.
queue_packages() {
	[[ -e "${UNIT_DIR}/token-ingest.service" ]] || return 0 # deploy/install.sh --with-token-ingest puts it there
	install_unit token-ingest.service
	install_unit nolimit-nightly.service
	systemctl --user daemon-reload
	systemctl --user is-active --quiet todoimpl-packages.service && return 0
	systemctl --user reset-failed todoimpl-packages.service 2>/dev/null || true
	step "todoimpl-packages.service builds the Dart programs"
	systemd-run --user --quiet --unit=todoimpl-packages --slice=todoimpl-side.slice \
		--description="todoImplementer: the Dart programs" --setenv=PATH \
		--property=RestartForceExitStatus="$QUEUED" --property=RestartSec=5 --property=StartLimitIntervalSec=0 \
		"${REPO_DIR}/scripts/build_packages.sh" || step "not started: run scripts/build_packages.sh"
}

# served_build: the build /version reports, empty while nothing answers.
served_build() {
	curl -fsS --max-time 2 "http://127.0.0.1:${APP_PORT}/version" 2>/dev/null | jq -r '.build // empty' 2>/dev/null || true
}

# restart_needed <expected> <force>: succeed when the board must restart to serve <expected> (T2513).
restart_needed() {
	local expected="$1" force="$2" file
	[[ "$force" == 1 ]] && return 0
	systemctl --user is-active --quiet "$PREVIEW_UNIT" && return 0 # it holds the port, not the board
	systemctl --user is-active --quiet "$UNIT" || return 0
	for file in "${UNIT_FILES[@]}"; do
		cmp -s "${DEPLOY_DIR}/${file}" "${UNIT_DIR}/${file}" || return 0
	done
	[[ "$(served_build)" != "$expected" ]]
}

# wait_for_build <expected>: poll /version until it reports that build; dump the journal and fail on timeout.
wait_for_build() {
	local expected="$1" served="" i
	step "waiting for /version on port ${APP_PORT} to report ${expected}"
	for ((i = 0; i < WAIT_TRIES; i++)); do
		served="$(served_build)"
		[[ "$served" == "$expected" ]] && return 0
		sleep "$WAIT_INTERVAL"
	done
	journalctl --user -u "$UNIT" -n 20 --no-pager || true
	if [[ -z "$served" ]]; then
		die "${UNIT} never answered /version"
	fi
	die "${UNIT} serves build ${served}, expected ${expected}: the new code is not what is running"
}

# ensure_linger: without lingering the user manager (and so the board and its turn units) only exists while kuhy
# is logged in; with it, everything is back after a reboot even before a login (DOCS-resilience.md).
ensure_linger() {
	[[ "$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null)" == yes ]] && return 0
	step "turning lingering on for $(id -un)"
	loginctl enable-linger "$(id -un)" || true
	[[ "$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null)" == yes ]] || die "lingering is still off for $(id -un): the board will not start at boot"
	step "lingering on"
}

main() {
	local force="${DEPLOY_RESTART:-0}"
	case "${1:-}" in
	--restart) force=1 ;;
	"") ;;
	*) die "usage: scripts/deploy.sh [--restart]" ;;
	esac
	add_user_bin_dirs
	ensure_tools uv jq
	local expected
	expected="$(head_build)"
	build_toolchain
	# A queued page does not hold the server back: it goes live now, with the page built last. A build that fails
	# here still ends the deploy.
	local page=0
	build_page || page=$?
	((page == 0 || page == QUEUED)) || exit "$page"
	if ((page == QUEUED)) && queue_page; then
		page=0
		step "no free build slot: ${PAGE_UNIT} builds the page when its turn comes"
	fi
	ensure_sdk_venv
	ensure_peer_mcp
	ensure_linger
	queue_packages
	if other_pc_runs_board; then
		install_units
		step "ready, not started: the other PC runs the board (failover.py starts it here when that PC is off)"
		return "$page"
	fi
	if restart_needed "$expected" "$force"; then
		restart_server
	else
		step "${UNIT} already serves ${expected} with these unit files: no restart (--restart forces one)"
		systemctl --user enable "$UNIT" # still started at boot (T1906)
	fi
	wait_for_build "$expected"
	step "serving build ${expected}"
	((page == 0)) || step "the page still waits for a build slot: run the same command again"
	return "$page"
}

main "$@"
