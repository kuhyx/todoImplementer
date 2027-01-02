# App errors: the board's own tickets (stalls, heavy builds, stray edits)

Split out of `DOCS-errors.md` (contract, sources, the loop, start gate, ship policy, settle, the page).

## Stalls (`stall/`, T2402, T2403)

Rule (kuhy, 2026-11-20): no running card goes more than 60 s between two real activities. A real activity is one
of the card's own `activity` events in `events.jsonl` (a tool call, text, a result), or the turn's newest tool result
or assistant message line in its stream, thinking included (T2418), at that line's own `timestamp` (T2447: claude
writes `system task_*` lines right after a result, so the last line alone hid it). The board's `system` lines,
claude's other stream lines and a touched file do not count, so nothing looks alive by pinging. An advisor call
(`server_tool_use`, answered in 60-140 s with nothing streamed) counts as work for 240 s after it (T2448). A live free worker of the card (`worker*.log.pid`
names a process) counts as work until its start plus its 3600 s timeout: its manager waits on it (T2451).
Its end (`worker*.log.exit`) is activity too, so the manager's quiet counts from the worker's end (T2468).
A sub-agent's own message lines count too: claude keeps its thinking, advisor call and text out of the turn's
stream, so the watch reads its transcript under `~/.claude/projects` (T2561). A stream line bigger than the
64 KB tail (a skill list) makes the readers look 4x further back, up to 16 MB (T2560).
The newest line is the newest stamp, not the line written last: claude writes a queued prompt late with the
stamp of its queueing (T2562).
A sub-agent writes nothing while it thinks, so a quiet card with a sub-agent request out (`api-request` with no
answer in its transcript) is held, up to 240 s from the request (`stall/hold.py`, `stalls-held.json`). The answer
judges it: its output tokens are taken to have come at 80 tokens/s (the slowest of 111 long sub-agent requests on
2026-11-27 ran at 82) up to the answer, and the quiet left before that is filed when over 60 s (T2563).

- `stall/watch.py` ticks every 10 s. A card with a live turn (`turn.pid` alive) whose last real activity is over 60 s
  old is one stall episode. A fresh turn counts from its start. An episode counts once however many ticks it lasts.
- A card in a tmux terminal (DOCS-term.md) has no `turn.pid`, so the watch never sees it: a transcript is written per
  finished block, never while the model thinks, so reading its growth would file every long reply (the false
  positives of this section). `term/status.py` judges those cards.
- A watch that did not run (a tick over 900 s after the one before: the night's suspend) counts quiet only from its
  wake-up: card c96b7ce5-0 was filed "quiet 27946 s: waiting on the model" on 2026-12-11 (ticket 00088843).
- The report's state root (`errors/sources.state_base`) refuses kuhy's real `~/.local/state` in any process that has
  pytest loaded: tests with a clock of 1000.0 had filed `parse-miss` and `slow-gate-test-s3` into the live store.
- Each episode is a line in `<run root>/stalls.jsonl`, its end another line with how long it was quiet.
  `<run root>/stalls.json` holds the open episodes, so a restart never counts one twice.
- Each episode also counts in the board's own contract report, `<error state>/app-errors/todoimplementer.json`
  (kind `perf.stall`). The errors loop turns the record into a ticket like any other app's.
- The signature is the cause (`stall/cause.py`): `stall-memory` (memory pressure on the user slice, checked first,
  because under pressure every other wait is a symptom), `stall-buildlock`, `stall-job-<tool>`, `stall-model`.
- `<tool>` is the program the job really runs, read from its whole script (`stall/program.py`), not the card's
  60-character line: env assignments, `cd`/`export`/`set`, chores (`cat > f <<EOF`, `rm`), heredoc bodies,
  `$(...)` and wrappers (`timeout`, `nice`, `capped.sh`, `systemd-run ... --wait`, `bash -c`) are skipped. A card's
  `scratch/` or `children/` script is `script`; only setup left is `shell`. There is no `stall-job-unknown`.
- A running card quiet over 1 min is reported and filed by this watch on its own: a 10 s tick, one ticket per cause.
- A session's own long command cannot cause one: every turn's `--settings` caps a Bash call at 40 s
  (`policy.turn_settings`, T2453); claude then backgrounds it and hands the model a result with 20 s to answer.
  The prompts' wait slices are 40 s too. Every turn runs with `--include-partial-messages` (T2452), so a long
  answer writes `stream_event` lines; a trailing one counts as activity, and they make no event, cost or context.
  So does a trailing `system thinking_tokens` line: claude interleaves them with the thinking deltas (T2469).
  A call that starts in the background is no cap's business, so two hooks close the rest (T2646): a `PreToolUse`
  hook on `Bash` (`runner/hooks/bash_bg.py`) denies `run_in_background` with a text pointing to `run_job`, and a
  `Stop` hook (`hooks/stop_bg.py`) blocks a turn's first end while a background shell job of its claude runs
  (the call claude moved at 40 s), telling the model to stop it and use `run_job`; the second end passes. Both
  are in `--settings` only when the peer server (`run_job`) is, fail open, and the prompt (`standing.WAITS`)
  says the same.
  Not fixed by either: `stall-buildlock` (a queued build); a closed ticket of it reopens when seen.
- A session runs its hooks with `packages/run_hooks`, a Dart program.
  - It takes the Python hooks when you make `~/.config/todoimplementer/python_side`.
- `stall/slowstep.py` finds a `stall-job` on a test step of a repo.
  - It knows `check_gate_stamp.sh step <id>`, `test_shard.sh <shard>` and `test.sh --shard N/M`.
  - The board writes it to `app-errors/slow-steps.json`.
  - Its type is `perf.slowstep` and its key is `slow-<step>`.
  - The repo of the card gets the fix.
  - The board sees it as a stall too.
- `gate.py` checks a `stall` card like each card of the board.
  The board starts it before the other error cards.

## Measuring the stall log (2026-12-04)

`scripts/stall_report.py` (read-only, `stall/tally.py`, `tests/stall/test_stall_tally.py`) prints `stalls.jsonl` as
a table: per signature its count and the episodes that began after each shipped guard (the 40 s Bash cap, the stall
clock fixes of 2026-11-27, the `timeout`/`tail` wait shims, the `run_in_background` deny), then every `stall-model`
episode with the stream gap behind it. `--longest CARD [--since EPOCH]` prints a card's longest gap between two
message or result lines in seconds: the proof line of a live model wait. Read 2026-12-04 (302 episodes, 14 cards):
every `stall-job-*` signature has 0 episodes after the guard that closes it (the last `job-tail` came 2 h before
the shims, the last `job-python3` 5 min before the background deny); `stall-buildlock` has none since 2026-11-27;
the only live signature is `stall-model`: 21 episodes since 2026-11-27 12:04, all of card bcf6a474-0 on a free
route (nemotron through the gateway, one answer after 100-515 s, nothing streamed), so the gap is the provider's.

We read the stalls of `3f9de200-0`, `ab42e0a7-0` and `d3142f69-0` on 2026-12-07.
The stall log shows `gap n/a` for pi turns.
Pi keeps its own log in `<card>/pi-sessions/*.jsonl`.
That log shows each slow call took `224 s`, short or long.
The gateway log tells us why: `docker exec omniroute tail /app/data/logs/application/app.log`.
The first model of `free-best` (`nvidia` nemotron) hit a `110 s` time cap.
OmniRoute then tried it once more and hit the cap again.
Next, `kilo-auto/free` gave its text in `2 s`.
No config told OmniRoute to race a slow model.
Commit `c7738e0` of `~/src/utils` holds the fix: `LATENCY` in `omniroute_offload/_gw_api.py`.
OmniRoute now starts the next model if the first sends no text in `15 s`.
For scale, `nvidia` sends its first text by `5.6 s` in 95 of 100 calls.
The health check runs each `10` minutes; it puts a lost config back.
For the live check, we sent `8` calls with tools while `nvidia` hung.
Each got its text in `2-16.3 s`; the last call with no race took `223.5 s`.

## Heavy builds (T2424)

kuhy, 2026-11-21: three builds run at once (DOCS-turns-builds.md), and "if we get a heavy build optimize the hell out of
it". The hold ceiling (`runner/holdceiling.py`) files every build that holds a build slot for over 60 s, once
per ticket, into `<error state>/app-errors/heavy-builds.json` (`runner/heavybuild.py`, kind `perf.heavybuild`).
The record's repo is the one the build ran in (the origin of its working directory, when the board has a clone), else
the one of the card that ran it (its run dir's `state.json`); the app is that repo's name; the signature is `heavy-<tool>-<step>` (`godot --import` is `heavy-godot-import`). The errors loop makes it
a part of that repo's card: make this build finish under 60 s. A build of no known card is not filed.

The full PC can slow a build down.
Then the repo has no bug.
We set this rule on 2026-12-24.
The server checks each held build each `2 s`.
It reads how long each thread ran.
It reads how long each thread had to wait for a `CPU`, too.
The server finds both counts in `/proc/<pid>/task/<tid>/schedstat`.
This wait counts each stop by a `CPU` cap, too.
`runner/contention.py` takes this wait off the build time.
Other work can fill the `RAM` or slow the disk, too.
This wait stops the build.
The server finds the wait for `RAM` in `memory.pressure` (the `full` line).
It finds the wait for a disk in the state of each thread.
The state `D` shows this wait.
The code takes the long one of the two waits off.
The log shows it as `stalled_s` (`RAM`) or `disk_s` (disk).
A build can fill a `RAM` limit of its own.
A build can read and write much data, too.
Then the code does not blame other work.
`/proc/<pid>/io` shows how much data the build moved.
`/sys/block/<disk>/stat` shows how much data all work moved.
The code blames other work only if that work moves much data.
So the board knows how long the build needs with no other work.
A build can fill each `CPU` with its own threads.
Then the code does not blame other work.
The server writes each count to `$TODOIMPL_HOME/held-meters.json` at each check.
`runner/heldsave.py` reads that file when a new server starts.
So the new server keeps each count.
The board can miss more than `15 s` when the server starts.
Then the code blames the build for that time.

- The repo gets a bug if its build needs `60 s` with no other work.
- It gets the bug too if other work cost less than `1 s`.
- The `Detail` line shows the `CPU` time, the wait, and the `load`.
- Else the board adds one count to its own `pc-overloaded` bug.
- All repos share this bug, and it asks for less work on the PC.
- An app window that froze while the PC stood still adds a count, too.
- `errors/overload.py` adds up the counts of all apps.
- The board adds one line to `$TODOIMPL_HOME/heavy-builds.jsonl` for each build past `60 s`.
- The line gives the build a `verdict`, `slow` or `overload`.

The disk, the net, or `RAM` can hold a build up.
The board counts that wait as the build's own time.

## Stray edits a deploy set aside (T2514)

A deploy that sets aside a board run's leftovers in kuhy's checkout (T2512; Ship and its deploy went in Step 3, `DOCS-landing.md`, "Since Step 3") keeps a stash
(`todoimpl-stray-<card>-<ts>`) and `<run>/deploy/stray-<ts>.patch`, untracked files included. `runner/stray.py`
then asks whether origin already holds that work: the stash merged into the incoming ref (base: the commit it was
made on) leaves origin's tree as is, and each untracked file is on origin with the same content. Yes: nothing to
do, the close evidence says "origin already holds them". No, or git cannot tell (a failed `ls-tree`, no origin branch, a patch `git stash show` could not write, which
then names the stash; T2518): the work is filed as kind
`work.stray` (signature `<sha256(patch)[:12]>-stray`, the same patch counts again) in
`<error state>/app-errors/stray-work.json` against the deploy's repo. The errors loop makes it a part of that
repo's card under the usual start gate. Its text (`ticket.STRAY_GOAL`) tells the session to read the stash in its
own worktree, land what is useful and drop the rest, never touch the stash in kuhy's checkout, and ask kuhy
nothing; "none of it is worth landing, because ..." counts as done: Ship closes such a part with no commit and
marks its ticket shipped, so the loop never files it again (T2518; an app error closed with no commit stays open, no-limit reds and heavy builds aside: T2665).
