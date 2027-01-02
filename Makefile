# Gates for todoImplementer. The commit hook (scripts/commit_gate.sh) runs the change's part for at most 10 s and the
# night run (`make -k test web`) every test; `make fast` (private scan, markdown names, web build, the tests a change reaches) is on demand. Lint, types, coverage and the line cap are no longer gated (kuhy, 2026-11-27, token spend).
# Heavy commands go through the shared resource cap (2 GiB, 10 % CPU, nice).
SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c
CAP ?= $(HOME)/.claude/scripts/capped.sh
UV := $(CAP) uv run --frozen
MESSAGE ?=

.PHONY: fast fast-steps fast-tests fast-chunks fast-chunk fast-finish web-test-part test-dir-chunks test-dir-chunk lines private md regressions lint types test test-shard test-cov cov-clean web web-build web-test packages apk relay-calls

# The tree's key is taken before the steps run and stored once they pass; pre-commit skips the gate for a
# tree that already passed (scripts/fast_stamp.py, T2410). A suite that already passed on this tree (the board's
# `make test` right before its `pre-commit run --all-files`) is not run a second time (T2485).
fast:
	@if python3 scripts/fast_stamp.py check 2>/dev/null; then echo "make fast: green (this tree passed already)"; exit 0; fi; \
	k=$$(python3 scripts/fast_stamp.py key); export FAST_KEY="$$k"; \
	$(MAKE) --no-print-directory -j$(JOBS) -O fast-steps; \
	python3 scripts/fast_stamp.py tested . "$$k" || $(MAKE) --no-print-directory fast-tests; \
	python3 scripts/fast_stamp.py record . "$$k"; echo "make fast: green"

# Every gate step marks the tree it passed on (KEY before, MARK after), so the steps a board session runs one
# per call count as a green `make fast` for the pre-commit hook too (T2485).
# Fail-soft: outside a git tree (a test's copy of this file) there is no key and nothing is marked.
KEY := k=$${FAST_KEY:-$$(python3 scripts/fast_stamp.py key 2>/dev/null || true)}
STAMP_MARK := [[ -z "$$k" ]] || python3 scripts/fast_stamp.py mark .
MARK = $(STAMP_MARK) $@ "$$k"; [[ -z "$$k" ]] || python3 scripts/fast_affected.py remember $@ "$$k"
# A step whose inputs did not change since a tree it passed on passes again (scripts/fast_affected.py skip).
SKIP = { [[ -n "$$k" ]] && python3 scripts/fast_affected.py skip $@ "$$k" && echo "$@: no input changed since a green tree"; }

# The checks run side by side; `test` runs after them on its own, because every capped job of one session
# shares one 20 % CPU pool and the xdist run needs all of it to stay under the 60 s scope cap.
fast-steps: private md web

# Only the test files a change can reach since the nearest green tree (scripts/fast_affected.py), in capped runs
# of under 60 s each. Exit 3 (a pin, the Makefile or a gate script changed, or no record yet) runs `make test`,
# whose shards record what every test file runs, for the next pick.
fast-tests:
	@$(KEY); $(DEPS_PTH); rc=0; python3 scripts/fast_affected.py run "$$k" -- $(TESTCAP) || rc=$$?; \
	if [[ $$rc -eq 3 ]]; then $(MAKE) --no-print-directory test; elif [[ $$rc -ne 0 ]]; then exit $$rc; fi; \
	$(STAMP_MARK) test "$$k"

# The same pick as separate calls, each one slot hold under 60 s (T2659): `make fast-chunks` prints the number of
# chunks, `make fast-chunk N=k` runs chunk k (1..that number), `make fast-finish` stores the record and marks the
# tests green. A whole-suite pick (exit 3) is `make test-shard` k=1..SHARDS, then `make test-cov`.
fast-chunks:
	@$(KEY); python3 scripts/fast_affected.py chunks "$$k"

fast-chunk:
	@$(KEY); [[ -n "$(N)" ]] || { echo "make fast-chunk N=<chunk number>" >&2; exit 2; }; $(DEPS_PTH); \
	python3 scripts/fast_affected.py chunk "$$k" "$(N)" -- $(TESTCAP)

fast-finish:
	@$(KEY); python3 scripts/fast_affected.py finish "$$k" && $(STAMP_MARK) test "$$k"

# Some test directories as separate calls (T2659): `make test-dir-chunks DIRS="tests/runner tests/errors"` prints the
# number of chunks, `make test-dir-chunk DIRS="..." N=k` runs chunk k. Each is one pytest under 60 s.
test-dir-chunks:
	@python3 scripts/fast_affected.py dirs count $(DIRS)

test-dir-chunk:
	@[[ -n "$(N)" && -n "$(DIRS)" ]] || { echo 'make test-dir-chunk DIRS="tests/x tests/y" N=<chunk number>' >&2; exit 2; }; \
	$(DEPS_PTH); python3 scripts/fast_affected.py dirs "$(N)" $(DIRS) -- $(TESTCAP)

# lines, regressions, lint and types stay as on-demand targets; the gate no longer runs them.
lines:
	@$(KEY); python3 scripts/check_lines.py; $(MARK)

private:
	@$(KEY); python3 scripts/check_private.py $(if $(MESSAGE),--message "$(MESSAGE)"); $(MARK)

md:
	@$(KEY); files=$$(git ls-files --cached --others --exclude-standard -- '*.md'); \
	if [[ -n "$$files" ]]; then bash scripts/check_md_naming.sh $$files; fi; $(MARK)

regressions:
	@$(KEY); python3 scripts/check_regressions.py; $(MARK)

lint:
	@$(KEY); $(UV) ruff check .; $(UV) ruff format --check .; $(MARK)

# Parallel mypy runs with a warm per-job cache under .mypy_cache/ (scripts/check_types.sh): cold ~9 s, warm ~2 s.
# `uv run mypy` syncs the venv and skips the build lock (a linter, T2415); the jobs then run the venv's mypy.
types:
	@$(KEY); $(UV) mypy --version >/dev/null && MYPY="$(CURDIR)/.venv/bin/mypy" $(CAP) bash scripts/check_types.sh; $(MARK)

# `make test` runs the SHARDS shards one after another, each ONE pytest run on TEST_JOBS xdist workers in its own
# capped scope at the 20 % CPU / 4 GiB ceiling (most tests wait on processes and sockets, so more workers than
# cores pay off), so each takes a build ticket of its own and none holds a slot for the whole suite (T2487: one
# run held it 58-79 s). Shards run in sequence: every capped job of one session shares one CPU pool. The coverage
# data lives in its own temp dir (COV_DIR): two runs in one worktree (a board restart re-runs the checks while the
# old run goes on) used to delete each other's files (T1920). Each shard's pytest basetemp is a temp dir its trap
# removes even when the run fails (T2412: a leftover basetemp once filled /tmp's inodes). No coverage is measured
# or enforced: a passing shard leaves an empty marker file in COV_DIR (the name is kept for the board's check steps).
JOBS ?= 4  # `make fast` steps side by side (T2410)
TEST_JOBS ?= 6
# Lock first, scope second (T2417): the uv shim queues on the build lock outside capped.sh's 60 s scope,
# then the tool inside starts at once under the held lock.
TESTCAP := uv run --frozen env CAP_CPU_PCT=20 CAP_MEM=4G $(CAP)
# The same for flutter where it is the board's queueing shim: web-build and web-test were cut at 60 s while they
# still waited for a slot (2026-12-24). No shim (a plain PC): no queue.
SLOT := $(wildcard $(dir $(shell command -v flutter))../buildlock.sh)
APPCAP := $(SLOT) env CAP_CPU_PCT=20 CAP_MEM=4G $(CAP)
# The venv hook that lets every Python a recording test run starts record too (scripts/deps_record.py).
# `uv sync` takes no place in the build queue, `uv run python` did: a chunk that met the queue's cap ran again from
# here, took a new place at the end and lost the one of its pytest, so it never ran (2026-12-30).
DEPS_PTH := { [[ ! -f scripts/deps_record.py ]] || \
	{ uv sync --frozen --inexact -q && .venv/bin/python scripts/deps_record.py >/dev/null; }; }
COV_DIR ?= .
# A shard records what each test file runs into COV_DIR/deps (nothing for the default COV_DIR, the worktree).
SHARD_DEPS = $(if $(filter .,$(COV_DIR)),,$(COV_DIR)/deps)

test:
	@$(KEY); d=$$(mktemp -d "$${TMPDIR:-/tmp}/todoimpl-cov.XXXXXX"); trap 'rm -rf "$$d"' EXIT; \
	for s in $$(seq 1 $(SHARDS)); do $(MAKE) --no-print-directory test-shard SHARD="$$s" COV_DIR="$$d"; done; \
	$(MAKE) --no-print-directory test-cov COV_DIR="$$d"; $(MARK)

# A board session runs the suite as SHARDS calls, each under 60 s (T2416): `make test-shard SHARD=k` for k in
# 1..SHARDS into one new COV_DIR, then `make test-cov` checks exactly those SHARDS markers exist (a missing one
# fails). Same tests as `make test`.
SHARDS ?= 16
SHARD_FILES = $(foreach k,$(shell seq 1 $(SHARDS)),$(COV_DIR)/.shard$(k)of$(SHARDS))
test-shard:
	@$(KEY); mkdir -p "$(COV_DIR)" && python3 scripts/test_shard.py $(SHARD) $(SHARDS) >/dev/null && \
	t=$$(mktemp -d "$${TMPDIR:-/tmp}/todoimpl-shard.XXXXXX") && trap 'rm -rf "$$t"' EXIT && \
	deps="$(SHARD_DEPS)" && { [[ -z "$$deps" ]] || $(DEPS_PTH); } && \
	$(TESTCAP) env -u FAST_KEY TODOIMPL_TEST_SHARD=$(SHARD)/$(SHARDS) TODOIMPL_DEPS_DIR="$$deps" \
	pytest -n $(TEST_JOBS) --dist worksteal --basetemp="$$t/tmp" -q && \
	: >"$(COV_DIR)/.shard$(SHARD)of$(SHARDS)" && \
	{ $(STAMP_MARK) shard$(SHARD)of$(SHARDS) "$$k"; }

test-cov:
	@$(KEY); for f in $(SHARD_FILES); do [[ -f "$$f" ]] || { echo "test-cov: missing $$f" >&2; exit 1; }; done; \
	echo "shards $(SHARDS) of $(SHARDS)" && \
	{ $(STAMP_MARK) cov-of-$(SHARDS) "$$k"; } && \
	if [[ -n "$$k" && -d "$(COV_DIR)/deps" ]]; then python3 scripts/fast_affected.py store "$$k" "$(COV_DIR)/deps"; fi

cov-clean:
	@rm -f .coverage .coverage.* .shard*of*

test-%:
	@$(UV) pytest tests/$* -q

# The page is the Flutter app (DOCS-native-app.md, "PC page"). The gate runs `web-build` then `web-test`, one after
# the other, each capped call under 60 s (T2411).
web:
	@$(MAKE) --no-print-directory web-build
	@$(MAKE) --no-print-directory web-test

# The Dart packages that take over from the Python server, one after the other.
packages:
	@for d in packages/*/; do (cd "$$d" && $(APPCAP) dart test) || exit 1; done

web-build:
	@$(KEY); $(SKIP) || PAGE_CAP="$(APPCAP)" scripts/build_page.sh; $(MARK)

# The app's suite no longer ends inside one 60 s cap (cut 2026-12-30), so it runs as APP_SHARDS calls, each with a
# slot and a cap of its own.
APP_SHARDS ?= 4
web-test:
	@$(KEY); $(SKIP) || for s in $$(seq 0 $$(($(APP_SHARDS) - 1))); do \
	(cd app && $(APPCAP) flutter test --reporter failures-only --total-shards $(APP_SHARDS) --shard-index "$$s") || exit 1; \
	done; $(MARK)

# One of those calls alone, PART 1..APP_SHARDS: together they take about 100 s, so a caller whose own step ends at
# 60 s (the no-limit runner, scripts/gate_steps.sh) runs one per step. All parts on one tree count as `web-test`.
web-test-part:
	@$(KEY); { [[ -n "$$k" ]] && python3 scripts/fast_affected.py skip web-test "$$k" && \
	echo "web-test: no input changed since a green tree"; } || \
	(cd app && $(APPCAP) flutter test --reporter failures-only --total-shards $(APP_SHARDS) \
	--shard-index "$$(($(PART) - 1))") && { $(STAMP_MARK) web-test$(PART)of$(APP_SHARDS) "$$k"; } && \
	{ [[ -z "$$k" ]] || ! python3 scripts/fast_stamp.py web-tested . "$$k" || \
	python3 scripts/fast_affected.py remember web-test "$$k"; }

# The kind -> route table both halves of the PC page's link are tested against (relay/kinds.py, http_calls.dart).
relay-calls:
	@PYTHONPATH=server uv run --frozen python scripts/relay_calls.py > contracts/relay-calls.json

# Release APK for a live check (T2483/T2506/T2687): one ABI per build, the device's own, like phone_deploy (T2685):
# arm64 for the Pixel, x64 when ADB_SERIAL names the emulator, APK_ABI=... to choose. Each ABI is a frontend
# compile plus a gen_snapshot of its own, so the fat arm64+x64 APK doubled the CPU work and held a slot 62 s under
# load. Lint disabled (T2506). The app store builds the published APK.
APK_ABI ?= $(if $(filter emulator-%,$(ADB_SERIAL)),android-x64,android-arm64)
apk:
	@cd app && flutter build apk --release --target-platform $(APK_ABI) $(APK_ARGS)
