# Turns: three builds at a time

Split out of `DOCS-turns.md` (model, effort, session, time limit, retries, kuhy's model pick, the watchdog, the context cap).

## Three builds at a time

kuhy's order: at most three builds run at once across all board sessions and the board's own checks
(2026-11-21; it was exactly one from 2026-11-11, after ~25 sessions building at once froze the PC; one slot let
heavy builds queue 4-6 deep for minutes). The per-card 10 GiB and board 18 GiB caps (T2405) keep three safe.
Code: `server/todoimpl/runner/buildlock.{py,sh}`; `buildlock.SLOTS` (`$TODOIMPL_BUILD_SLOTS` in tests).

- The lock is `SLOTS` flock files: `$TODOIMPL_HOME/build.lock` (slot 0, the one old wrappers take) and
  `build.lock.1`, `build.lock.2`; each slot's `<lock>.holder` says `<card> (<cmd>) since <t>`, and a waiter
  prints `waiting for build lock held by <holders, joined by +>; <n> ahead` to stderr once, then waits. Nothing
  times the wait out. With no `TODOIMPL_BUILD_CARD` (a `systemd-run` job) the card is the board run dir the build
  runs in (an umbrella child's own); outside one the holder line names the git repo instead, `?` only when
  neither is known (T2516). The ticket keeps a card id or `?`: the hold ceiling and heavy-build report read it.
- Slots (T2419, T2420): a waiter goes once fewer than `SLOTS` live tickets are ahead of it, then takes the first
  free slot (all busy, from an old wrapper or a hand-held lock: it waits on slot 0). It blocks on the nearest live
  ticket for 2 s at a time (`buildqueue.RECHECK`) and counts again, so any build that ends lets it on.
  `bgwait.waiters` sees a waiter on any slot file or ticket; the stall detail names the longest holder (T2421).
- Arrival order (T2164, `runner/buildqueue.py`, same protocol in the wrapper): a build first takes the next
  ticket `build.queue/<12 digits>` under `build.queue.lock` and flocks it while it waits and builds; it waits
  for its turn as above, then takes a slot lock (an old wrapper or a hand-held lock on `build.lock` still holds
  slot 0). A ticket whose flock is free is dead (killed waiter, reboot) and is removed by whoever meets
  it. A ticket's line: `<pid> <wait|held> <card> (<cmd>) since <t>`; `buildlock.sh --queue` lists them in order.
- A board check keeps its place across a server restart (T2168): its ticket ends in ` board`; dead, it is
  stamped `gone` and kept 5 min (`buildqueue.RESERVE`), passed over by every waiter, and the restarted server's
  same check (card and command) takes it back. Unclaimed after 5 min, the next look removes it.
- No whole scripts (T2165): `buildlock.sh bash x.sh` (any shell, python or node with a script, `-c` or stdin,
  also behind env, nice, timeout, capped.sh; or a script path) never takes the lock: it prints a one-line hint
  and runs the script unlocked with the shims first on PATH, so each heavy tool inside locks itself; the exit
  code is the script's, so a caller (siege's `hold_build_lock`) never breaks. Under a held lock it runs as
  before. The script it ran unlocked is kept in `TODOIMPL_BUILD_SCRIPT_UNLOCKED`; when the same command comes back
  (siege's wrapper finds the godot shim first on PATH and wraps itself again), it holds the lock for the whole
  script instead, since another unlocked run would exec in a loop forever (T2642). Better: run the script plainly; the Bash tool's PATH has the shims; a `systemd-run` job needs
  `-E PATH -E TODOIMPL_BUILD_CARD` (a repo's `scripts/bg.sh` passes PATH). `python -m x` is one tool.
- Hold ceiling (T2166, `runner/holdceiling.py`, a server thread): every 10 s it samples each holding ticket's
  process tree (every slot, T2422); 2 min with no CPU beyond 1 %, no read or write bytes, no new or gone process and none in disk
  sleep, and it sends the wrapper SIGUSR1: the wrapper lets go of the lock and ticket, the tool runs on unkilled,
  and the card (or the run dir the wrapper works in) gets a `system` activity event. The server's own checks
  and a pid that is no buildlock.sh are skipped.
- No touching by hand (T2167): the standing prompt forbids it, and a `flock` guard shim (in
  `buildlock_queue.sh`, sourced by the wrapper) queues it: a blocking flock on build.lock (a path or an fd, as
  phone_deploy's `board_lock_first` holds it for a deploy) takes a ticket and waits its turn, `flock -n` fails
  while anyone is queued, the holder or queue files exit 2, and under a held lock it runs as asked. A Bash deny
  rule would be inert: kuhy's session policy has `deny: []`.
- Every turn and every card terminal (`term/host.py`, `card_env`, 2026-12-23) gets one-line shims in `$TODOIMPL_HOME/shims` (flutter, dart, gradle, java for `./gradlew`, pnpm,
  npm, yarn, vite, vitest, cargo, go, cmake, ninja, godot, pytest, uv) that run
  `buildlock.sh <tool>`, plus the `flock` guard. `make` is no shim (T2415): a gate step like `make lint` did
  0.04 s of work but queued minutes; each tool its recipes run locks itself, and `uv run <linter>` (the lanes'
  linter list, `buildlock.LINTERS`) and `flutter|dart analyze` skip the lock. `pre-commit` is no shim either (T2655): its gate's nested tools lock one by one, so no hold of one hook run passes the 60 s cap. A plain make+gcc build runs unlocked. `ensure` deletes a shim
  that left the list, so running sessions drop it at the next turn.
- A git hook under kuhyx/utils `gate_cap.sh` never queues (072e36aa, `in_gate`): it has 10 s in all, and 2 GiB and
  3 threads at most, so waiting for a turn would only fail the commit. The wrapper reads that from its cgroup
  (`gatecap.slice`), not from a variable.
  Never node, npx, uvx, git, python or claude: MCP servers and claude itself use them.
- A gate or suite run as separate calls (T2659): `make fast-chunks` prints how many pytests the pick has (exit 3: the
  whole suite, so `make test-shard` k=1..SHARDS then `make test-cov`), `make fast-chunk N=k` runs chunk k alone (one slot
  hold, under 60 s), `make fast-finish` stores the record and marks the tests green once every chunk ran. Named test
  directories go the same way: `make test-dir-chunks DIRS="tests/runner tests/stall"` counts, `make test-dir-chunk
  DIRS="..." N=k` runs one. The chunk size is `fast_affected.CHUNK_BYTES` of the suite's test bytes, the same rule as
  `make fast` itself, and the split is the same in every call.
- Waits end within 40 s (T2591): the `timeout` and `tail` shims (`waitshim.sh`) cut `timeout N` around a
  waiter (tail, inotifywait, sleep, `gh ... watch`, `journalctl -f`) to 40 s when N is longer, and end a
  following `tail -f/-F` after 40 s, with one stderr line. The session checks the job and waits again.
- The shims reach claude's Bash tool through `CLAUDE_ENV_FILE` (`$TODOIMPL_HOME/shims-env/<card>.sh`, sourced
  before every Bash command), not a PATH prefix: kuhy's zshrc puts `~/.local/bin` (flutter, dart, uv, pytest)
  in front of any inherited PATH. MCP servers and hooks keep the plain PATH, so none of them can hold the lock.
- One compile (38ffe144, d488fb1a): `flutter test` compiles every test file on its own, one after another, so 67
  files took 67-127 s however wide the run. In a package whose `dart_test.yaml` holds the line
  `# buildlock: one-compile` the wrapper adds `--experimental-faster-testing` (one compile, all files in one
  `flutter_tester`; 38 s, the same 349 tests). It stays off for a single file, coverage, `--platform`, `-d` and
  `integration_test`. The files then share one process: a test that waits a fixed real time for work of its own
  fails there first; make it wait for the result. Opt in once the suite is green with the flag three times in a row.
  A test that writes files takes its directory from `app/test/support/scratch.dart` (memory): on a disk the builds
  keep busy, one flush took seconds and three tests ran into their 30 s limit.
- A big one-compile suite runs in parts (1b05a45d): one compile also means one thread for all tests, so kartka's
  516 files took 80 s and its real-time tests starved. From 80 test files on, `flutter_parts.py` (copied next to
  the wrapper) starts one flutter per 40 files, at most 4, side by side in the one slot. Each gets its share of
  the files (dealt by their `runAsync` calls, the only place a widget test waits in real time: 931dbccf), `--concurrency=1` and its own build dir (`build/partN`, set through `XDG_CONFIG_HOME`), and the last
  line sums them up. A small suite takes a build dir no other run holds (`build/partN.lock`) too: two one-compile
  runs that shared one overwrote each other's compiled tests, and failed or hung. A run with `--file-reporter`,
  shards, `--machine`, a JSON reporter or `--update-goldens` stays whole.
- One bundle for coverage (2637d18d): `--coverage` rules out that mode, and each test file's own program goes to
  the disk, so personal-finance's 26 files took 14-21 s, and 49-111 s from cold on a busy disk. With the line
  `# buildlock: one-bundle-coverage` in `dart_test.yaml`, `flutter_parts.py` writes one test file that calls the
  `main()` of all (`build/bundle/<hash>/all_test.dart`) and flutter compiles that: 23-24 s on the same busy disk,
  same tests, same lines. The files then share their statics too, more than in one-compile mode, so it is a line of
  its own. The plain command runs when a file has a library annotation, a golden or a `flutter_test_config.dart`.
- The server writes the wrapper and the shims when it starts, so a deploy reaches open terminals at once.
- APK builds (04402c9a): Gradle runs one task of a project at a time, so Flutter's 25 s Dart compile held `:app` and
  R8, dex and packaging queued behind it. `app/android/flutter_worker.gradle` runs the compile in a Gradle worker
  and starts it once `:app` is configured, so they overlap: 69 s became 41-44 s (all three ABIs, cold; 62 s with 12
  more busy processes in the card's scope), with the same APK. kuhy's other Flutter apps carry the same file. JVM flags
  and a larger Dart heap gained nothing; 15-18 s of the rest is one single-threaded Dart kernel compile.
- Under a held lock `TODOIMPL_BUILD_LOCK_HELD=1` is set, so nested tools (flutter -> gradle -> java, uv ->
  pytest) run at once. A version or help probe (`--version`, `-version`, `version`, `--help`, `-h`, `-V`, `help` as
  the only argument) and a long-running server skip it, since it would hold a slot for as long as it serves
  (T2516): `dev`, `serve`, `start`, `preview`, `watch`, `mcp-server` (also after `run`), a package runner's
  `[exec|dlx|x] <bin> dev` (`pnpm exec astro dev`; never after `add`, `install` and other package verbs), `vite`
  unless `build` or `optimize`, `firebase emulators:start`, a Firebase emulator jar (`java -jar` a path under
  `firebase/emulators/` or a `*-emulator-*.jar`), and `dart [run] FILE.dart` when FILE binds a server socket
  (`HttpServer.bind`: google-calendar-client's demo server held a slot for as long as it was used, 29615ef4).
- `uv pip|sync|lock|add|remove|venv|python` skips the lock (`FETCHES` in the wrapper): it waits for the network, not
  the CPU. One 158 MB wheel at 300 KB/s held a slot for 8.5 min while other builds queued (931dbccf). A package uv
  builds from source still queues, because cargo, cmake and ninja have shims of their own.
- `flutter|dart pub get` skips it too (also after `fvm`): it fetches packages and compiles nothing. One was
  26th of 29 in the queue (8c36dae9).
- `dart format` skips it as `ruff format` does (8c36dae9).
- `sdkmanager`, `avdmanager` and `apkanalyzer` skip it too (`SDKTOOLS`). They get or read files.
  They build no code. One held a slot for more than a minute.
- Only the wrapper's bash holds the lock fds; the tool runs without them (in the background, so the wrapper hears
  SIGUSR1 and forwards TERM, INT as TERM, and HUP), so a daemon it leaves never keeps the lock.
- The board's checks (`checks.run_capped`: done_check, `make test`, pre-commit, gate steps) take
  a lane before their timeout starts (T2186, `runner/lanes.py`). `lanes.classify` calls a command `light` only when
  every part (split on `;`, `&&`, `||`, `|`; `timeout`, `uv run`, `python -m`, `VAR=` peeled) is a known linter
  (ruff, mypy, pyright, shellcheck, shfmt, black, isort, flake8, pylint, bandit, codespell, yamllint, actionlint,
  markdownlint, eslint, prettier, git, plus head/tail/grep/wc/sort/cat as output filters), or `pre-commit` when no
  hook `id`, `name`, `entry` or `language` of the repo's config names a build tool, `build`, `test` or `tests`
  and no repo script an entry runs mentions one. Everything else (make, flutter, uv sync, scripts, `$(...)`,
  subshells, an unreadable config) is `heavy`. A heavy check takes the build lock as above; a light one takes the
  one-slot `$TODOIMPL_HOME/light.lock` (holder in `light.lock.holder`, same wait line), so a check wrongly called
  light costs at most one extra build next to the one build: the 2-slot fallback. Both run under capped.sh.
- Queue and run time are separate (T2185): `run_check` writes one event per check, `check <name>: lane=<heavy|light>
  queue=<s> run=<s> exit=<n|timeout> [behind=<holder>]` (a restart resets the queue part). While a check queues
  the card's `current` reads `⏳🔒 <holder> <HH:MM>` (the idle-turn line below, `bgwait.holder`; a ship step reads
  `shipping: <step> ⏳🔒 ...`), through `stepwatch.Watch` that `Driver.run` installs per drive (umbrella round
  checks copy the context into their pool threads). Of the 212 min the analysis of 2026-11-19 called scheduler
  queueing, 139 min were kuhy's own spec answers and 73 min were checks queued here (T2187); `Engine._take` waits
  only on the usage limit, a retry timer and the per-repo lock (`DOCS-repotask.md`).
- Turn env build tuning (`buildlock.TUNING`): `GRADLE_OPTS` (no daemon, 4 workers, `-Xmx3g`, C1 and one GC thread:
  kartka's release APK takes 42 s and 180 s of CPU, not 50 s and 475 s, 9b61aed5; it beats `~/.gradle/gradle.properties`) and
  `CARGO_BUILD_JOBS=4`; no `MAKEFLAGS` (make already runs one job; `-j4` would raise it). The standing prompt says a wait is normal and never to kill a waiting build.
- An idle turn names its wait (T2124, `runner/bgwait.py`): once a turn's result is in and its stream has been
  silent 1 s, the follower looks every 1 s at the live shell jobs below claude. If a waiter on `build.lock` (a
  `->` line of `/proc/locks`) is the card's (below claude, cwd in the card's run dir, or `TODOIMPL_BUILD_CARD`
  in its environ; a `systemd-run` job is no child of claude) the card's line reads `⏳🔒 <holder> <HH:MM>` (the
  holder's card, or its command when the card is `?`, and since when it holds); else `⏳ <job command> <HH:MM>`.
  It sits in `state.extra.waits_for`, is saved and announced as a stage event, and is cleared when the stream
  speaks again and when the turn ends.
- The turn's 4 h clock (`$TODOIMPL_TURN_TIMEOUT`) stands still while its only live work waits on the lock
  (T2270, `runner/turnclock.py`): every 1 s the host checks that the stream did not grow since its last look and
  that `bgwait.scan` finds a waiter on the lock that is the card's (same attribution as the card's line, also a
  `systemd-run` job in the run dir). Then the deadline moves on by that second. The lock path travels in
  `<stem>.invoke.json` (`lock`); a host started by an older server has none and counts every second. A second
  job that works beside a waiting one also stops the clock; other cards' holds are bounded, so the turn is not.
- Not locked on purpose: a job started with `systemd-run` that keeps the user manager's PATH (no shims). It may
  outlive the turn, and a server or watcher there would hold the lock for good; the slice caps its memory. A
  job that passes PATH on (a repo's `scripts/bg.sh` does) takes the lock, with `?` as its card.

## High cards get the build slots first (`T2683`)

kuhy saw high cards wait for low cards on 2026-12-07.
The board had run those low cards on its own.
`buildqueue.py` holds the code; `buildlock_queue.sh` keeps the same rules.

- Each card in line gets a rank. `high` gets 0, `medium` gets 1, `low` gets 2.
- Two cards of one rank keep the old rule. The first to come gets the first slot.
- No one stops a build that holds a slot.
  Each held build counts as one in front of the rest.
- A card counts each held build in front of it.
  It counts each wait with a rank that beats its own too.
  The card takes a slot when it counts less than `SLOTS`.
- One word in the file `<run>/priority` sets the rank.
  A child card of an `umbrella` reads its own `<run>/priority`.
  Its turn puts the rank of the `umbrella` there.
  With no file or an odd word, the card gets `medium`.
- The board writes that file at the start of each drive and each turn.
  It writes it once more when kuhy picks a new rank.
- No card waits for good: 10 min in line make it rank as `high`.
  The board sets that time in `buildqueue.AGED` and the shell's `AGED`.
- The clock reads the `since` time in the card's line.
  A `parked` card keeps that time when it comes back.
  A board check keeps that time too.
- A card checks the line once more each `2 s`.
  A new pick can change its rank.
- With one slot, a card holds a wait on a held build's lock.
  The end of that build frees the card.
- We keep the old rules for `dead` lines, `board` spots and `parked` lines.
  We keep the hold cap and the `--queue` list as well.

## Why the lock has three slots

We timed 108 builds on 2026-12-24.
The PC held one, two or three builds at a time.
Each build kept 81 to 84 % of its full speed.
The count of builds did not change that.
So three slots do the most work.
Two slots would do a third less.
