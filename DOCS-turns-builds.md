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
- Each look now costs less work.
  A far build starts no new tool for each `ticket`.
  A far build puts a `15 s` gap at most between looks.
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
- `DOCS-build-watch.md` shows the Dart program that does this now.
- Hold ceiling (T2166, `runner/holdceiling.py`, a server thread): every 10 s it samples each holding ticket's
  process tree (every slot, T2422); 2 min with no CPU beyond 1 %, no read or write bytes, no new or gone process and none in disk
  sleep, and it sends the wrapper SIGUSR1: the wrapper lets go of the lock and ticket, the tool runs on unkilled,
  and the card (or the run dir the wrapper works in) gets a `system` activity event. The server's own checks
  and a pid that is no buildlock.sh are skipped.
  - A stuck test wakes up each 2 min.
  - The board sees no work in that.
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
- `DOCS-turns-builds-speed.md` shows how one build gets fast.
- `DOCS-turns-builds-disk.md` shows how a build gets the disk and the RAM.
- `DOCS-turns-builds-slots.md` shows how builds share the slots and the RAM.
- The server writes the wrapper and the shims when it starts, so a deploy reaches open terminals at once.
- Under a held lock `TODOIMPL_BUILD_LOCK_HELD=1` is set, so nested tools (flutter -> gradle -> java, uv ->
  pytest) run at once. A version or help probe (`--version`, `-version`, `version`, `--help`, `-h`, `-V`, `help` as
  the only argument) and a long-running server skip it, since it would hold a slot for as long as it serves
  (T2516): `dev`, `serve`, `start`, `preview`, `watch`, `mcp-server` (also after `run`), a package runner's
  `[exec|dlx|x] <bin> dev` (`pnpm exec astro dev`; never after `add`, `install` and other package verbs), `vite`
  unless `build` or `optimize`, `firebase emulators:start`, a Firebase emulator jar (`java -jar` a path under
  `firebase/emulators/` or a `*-emulator-*.jar`), and `dart [run] FILE.dart` when FILE binds a server socket
  (`HttpServer.bind`: google-calendar-client's demo server held a slot for as long as it was used, 29615ef4).
- The build queue reads `fvm dart` as `dart`. So a server that starts with `fvm` holds no slot.
- The queue reads a Dart file that waits for you as a server. It holds no slot.
- The queue reads a Dart script with a long sleep. Such a script checks a live app.
  It holds no slot.
  A Dart script that starts a process holds a slot. A test file holds a slot.
- The queue reads a Python server that `uv run` starts as a server too.
  The file calls `serve_forever()` or `uvicorn.run()`. It holds no slot.
  A test can run its server in a thread. That test holds a slot.
- `uv pip|sync|lock|add|remove|venv|python` skips the lock (`FETCHES` in the wrapper): it waits for the network, not
  the CPU. One 158 MB wheel at 300 KB/s held a slot for 8.5 min while other builds queued (931dbccf). A package uv
  builds from source still queues, because cargo, cmake and ninja have shims of their own.
- `flutter|dart pub get` skips it too (also after `fvm`): it fetches packages and compiles nothing. One was
  26th of 29 in the queue (8c36dae9).
- `dart format` skips it as `ruff format` does (8c36dae9).
- `ninja -t` skips it too. It builds nothing and ends at once.
  `cmake` runs it twice for each build.
- `sdkmanager`, `avdmanager` and `apkanalyzer` skip it too (`SDKTOOLS`). They get or read files.
  They build no code. One held a slot for more than a minute.
- Only the wrapper's bash holds the lock fds; the tool runs without them (in the background, so the wrapper hears
  SIGUSR1 and forwards TERM, INT as TERM, and HUP), so a daemon it leaves never keeps the lock.
- The board puts each check in a lane.
  The file `runner/lanes.py` has the rules.
  A style check takes the light lane.
  The check of the repo rules takes it too. It reads files for one second.
  A package install takes no lane.
  A build takes the build lock.
  The board sees a new check as a build.
- Queue and run time are separate (T2185): `run_check` writes one event per check, `check <name>: lane=<heavy|light>
  queue=<s> run=<s> exit=<n|timeout> [behind=<holder>]` (a restart resets the queue part). While a check queues
  the card's `current` reads `⏳🔒 <holder> <HH:MM>` (the idle-turn line below, `bgwait.holder`; a ship step reads
  `shipping: <step> ⏳🔒 ...`), through `stepwatch.Watch` that `Driver.run` installs per drive (umbrella round
  checks copy the context into their pool threads). Of the 212 min the analysis of 2026-11-19 called scheduler
  queueing, 139 min were kuhy's own spec answers and 73 min were checks queued here (T2187); `Engine._take` waits
  only on the usage limit, a retry timer and the per-repo lock (`DOCS-repotask.md`).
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
- A deploy puts its page build in front of each card in line.
  That one build shows the work of all cards.
- The clock reads the `since` time in the card's line.
  A `parked` card keeps that time when it comes back.
  A board check keeps that time too.
- A card checks the line once more each `2 s`.
  A new pick can change its rank.
- With one slot, a card holds a wait on a held build's lock.
  The end of that build frees the card.
- We keep the old rules for `dead` lines, `board` spots and `parked` lines.
  We keep the hold cap and the `--queue` list as well.
