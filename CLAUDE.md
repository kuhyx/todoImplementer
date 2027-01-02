# todoImplementer

Board that plans, implements, reviews, verifies and ships (by itself once green) todo-app notes with headless Claude Code
sessions. Spec: `DOCS-spec.md`; kuhy's decisions Q1-Q17: `DOCS-spec-decisions.md`; permission blocks, turns that outlive the server, phone criteria: `DOCS-spec-selfheal.md`. Lessons carried over from the predecessor: `DOCS-lessons.md`. Claude API key lifecycle: `DOCS-apikey.md`. Free API credits, routes, overage guard: `DOCS-credits.md`. Sessions land their own work (grant, rebase, deploy line): `DOCS-landing.md`. Model, effort, live-check role, turn limit, retries: `DOCS-turns.md`; three builds at a time: `DOCS-turns-builds.md`, how one build gets fast: `DOCS-turns-builds-speed.md`, its disk and RAM: `DOCS-turns-builds-disk.md`; lean MCP, own python user site, lean first call: `DOCS-turns-lean.md`. Umbrella notes (many per-repo tasks, one card, the exponential ramp): `DOCS-umbrella.md`; the ONE automatic note (every ticket, Sonnet, lowest priority, after kuhy's tasks) and its Opus babysitter (T2687), and the older `Tier: free` / `Tier: haiku` notes: `DOCS-umbrella-onenote.md`; free-worker command, free harness, coaching, issue log: `DOCS-umbrella-free.md`.
Cheap tier (Sonnet manager, free models, Opus escalation), human-made-first order and kuhy's `~/src` checkouts
(free-worker wall, per-turn edit log): `DOCS-tiers.md`.
Multi-day survival (kills, reboot, power cut, no internet, gateway down, durable writes, backoff ladder): `DOCS-resilience.md`.
Umbrella tracking view and the free-token strip (gateway quotas, cooldowns, ETA): `DOCS-tracking.md`; the cap for each day: `DOCS-tracking-allowance.md`.
Merging similar tasks (Haiku groups, merged by the board itself with no click, umbrella notes, CLI): `DOCS-merge.md`.
Manual Claude Code sessions (status tags, resume, mark, delete, guard, phone): `DOCS-sessions.md`, talking to one: `DOCS-sessions-talk.md`; the laptop's and the phone's: `DOCS-sessions-devices.md`; as board cards: `DOCS-term-sessions.md`; after a reboot: `DOCS-term-reboot.md`; the app's slim sheet: `DOCS-term-slim.md`, a permission prompt's Allow and Deny: `DOCS-term-asking.md`; what reads as Working or Needs you: `DOCS-term-status.md`.
Cards as Claude Code terminal sessions in tmux (host, status hook, Send, attach): `DOCS-term.md`; the automatic note's overseer: `DOCS-term-autopilot.md`; a card with one of kuhy's Android apps is told to put its build on his app store (`kuhyx/app-store`, `~/src/app-store/scripts/store.sh release`): `DOCS-appstore.md`.
One card, one run per repo (parts, ticks): `DOCS-repotask.md`; section-run transition, a repo's open notes fold into one note by themselves:
`DOCS-repotask-migrate.md`; kuhy's own task from the board (`POST /api/new-task`): `DOCS-repotask-newtask.md`.
Priority picker, Backlog order, Start confirm modal: `DOCS-priority.md`.
Asks as buttons in the note (`ask` block: choice, command, screenshot, risk rule, 24 h auto-adopt, sweep): `DOCS-asks.md`.
Phone over mobile data (Host-based device gate, pairing QR, cookie, device store, exemptions): `DOCS-phone.md`.
Native Flutter app (phone + PC, Firebase RTDB relay, notes through his app-store; the PC page is the same app): `DOCS-native-app.md`; relay kinds,
nodes and guards: `DOCS-native-app-relay.md`; how a node is written and read:
`DOCS-native-app-relay-publish.md`; notifications (app-store wakes the app): `DOCS-native-app-relay-wake.md`; what the phone keeps
and how it saves its charge: `DOCS-native-app-relay-phone.md`; an update while the app is in use: `DOCS-native-app-update.md`.
Page load budget (1 s, 14 KB), kept answers, light answers, message drafts, the kept CSRF token: `DOCS-page-load.md`.
App errors become tickets (contract, sources, start gate, ship policy): `DOCS-errors.md`;
the board's own slow steps, heavy builds and stray edits: `DOCS-errors-stalls.md`; the watcher of the builds: `DOCS-build-watch.md`; the worker of the phone: `DOCS-relay-worker.md`.
One part per error signature and per issue, twins folded, every reporting source: `DOCS-errors-dedup.md`; the tick in Dart: `DOCS-errors-tick.md`.
Notes with no repo (Haiku triage: new_repo, existing_repo, all_repos, research, manual; new repos; research cards): `DOCS-triage.md`.
The short title of each tile (8 words at most, by Haiku): `DOCS-short-titles.md`.
Done manually, both ways (click closes the notes and rests the card; a note done in the todo app does the same): `DOCS-manual.md`.
The Notes page (each note, done or not; it took the place of the Todo app): `DOCS-notes-page.md`.
Sessions message each other without kuhy (loopback `/api/peer`, `peer` MCP tools and CLI, envelope, limits): `DOCS-peer.md`.
Tokenless work while no Claude route runs (trigger, repo visits, autofix commits, tickets, strip row): `DOCS-nolimit.md`.

## Commands

- run: `./run.sh` (`scripts/deploy.sh`: deps, build, restart unless HEAD is served, check `/version`; then opens the page; with the board on the other PC it starts nothing and opens the public page: `DOCS-resilience.md`, "One PC runs the board")
- deploy: `git -C ~/src/todoImplementer pull --ff-only && ~/src/todoImplementer/scripts/deploy.sh` (the live unit runs from `~/src/todoImplementer`; `DOCS-landing.md`)
- test: `make test`
- nightly: `make -k test web packages` (every pytest, the app's tests, the page build and the Dart packages; the night run calls it: `DOCS-nolimit-night.md`)
- test-changed: `scripts/test_changed.sh`
- lint: n/a: dropped (kuhy, 2026-11-27, token spend); `make lint` still runs ruff on demand
- coverage: `.venv/bin/python -m pytest -n 4 --dist worksteal -q --cov=todoimpl --cov-branch --cov-report=xml`
- coverage-gaps: `coverage-gaps coverage.xml`
- apk: `make apk` (release APK, one ABI: arm64 for the Pixel, x64 with `ADB_SERIAL=emulator-5554`; the app store builds the published one)
- gate: `make fast` (private scan, markdown names, web build, existing tests)
- gate-steps: `scripts/gate_steps.sh` (the same gate as one command per line, each under 60 s: the no-limit runner runs them as separate steps, T2676); `scripts/gate_steps.sh --run` runs them, three side by side

## Rules

- **Done means build + existing tests pass** (the hook tests the change in 10 s at most; the night run
  runs every pytest and web test, `make fast` does the same on demand). No GitHub Actions (kuhy, 2026-12-24). No lint, type check, coverage threshold, line cap or regression-tag gate (kuhy, 2026-11-27).
- **Restarting or deploying the server (`scripts/deploy.sh`) is always safe while sessions run**: turns are their
  own systemd units and the new server adopts them on start (DOCS-spec-selfheal.md, "Turns outlive the server").
- **One server-computed status per task.** The page never computes status; actions are offered only when they can
  succeed and a disabled one carries its reason. A change shows within 100 ms; a wait of 1 s or more shows
  `LoadProgress`: the bar, the step that runs, how many steps, the time so far (`DOCS-page-load.md`).
- **A test never shows on kuhy's board or phone** (kuhy, 2026-12-29: "I get confused them with real cards"). Start a
  throwaway `claude` only in `~/.cache/todoImplementer/test-sessions/<name>`: the board, the app and the notifications
  skip that folder. Never make a test note or card in his real todo app. Delete the test when its check is done.
- Markdown: only `README.md`, `CLAUDE*.md`, `DOCS*.md`. Tasks live in the todo app, never in a TODO file.
- Python 3.15.2 (newest stable, enforced by the freshness gate), uv, exact pins, newest stable. Runtime deps: stdlib,
  plus `httpx`, `crdt-sync` and `rtdb_relay` for the relay worker (kuhy,
  2026-11-16; `DOCS-native-app.md`), and `msgspec` (fast run-file JSON reads for `/api/board`, kuhy, 2026-12-04;
  `server/todoimpl/fastjson.py`), and `pillow` (board turns' screenshots shrink to a 1,280 px long side in the trim
  proxy, token round 2026-12-11; `server/todoimpl/runner/imgshrink.py`). UI: one Flutter app (`app/`) for the phone and the PC page; no second frontend.

## Boundaries

- Always: commit through the hook (`scripts/commit_gate.sh`: the change's checks and tests, 10 s at most); a test the night
  run finds red comes back as a ticket; keep the server on 127.0.0.1 with Origin and CSRF checks on every POST.
- Ask first: new dependencies, new endpoints or schema changes, anything that touches `~/src/todo`, the Caddy
  or systemd setup, or a real repo; creating the GitHub repo.
- Never: force-push, write outside a task's worktree and run dir (defaults of a board session, see below), commit
  `*.zip` or secrets, copy code from the predecessor, edit the todo app's code (a board session may, in its own worktree), add video recording, remote hosts, meetings or Windows/macOS.
- Session policy (kuhy's call, 2026-11-06): `~/.config/todoImplementer/session-policy.json` (`$TODOIMPL_POLICY`; keys
  `permission_mode`, `add_dirs`, `disable_hooks`, `deny`) can loosen the push and outside-worktree limits for board
  sessions (loose mode, more dirs, hooks off, no deny list) and lifts the auto-allow never-list. See `DOCS-spec-selfheal.md`,
  "Permission blocks heal themselves".
