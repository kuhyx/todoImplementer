# App errors become self-fixing tickets

kuhy's rule (2026-11-17): every app error, and every wait the user sees for more than 1 s, is reported by the app,
becomes ONE ticket per identical error, and the board works on it with no questions until it is fixed, shipped and
deployed. kuhy's rule (2026-11-27, T2582): other apps' reports have the lowest priority. Their card starts by
itself only when no other run works, is queued or paused, and only while weekly Claude usage is under 80 % or free
credits are ready; it runs on Sonnet 5.5; a Start click of kuhy's starts it at any time. The board's own tickets
(its stalls and errors, slow steps, heavy builds, no-limit reds, stray edits) keep going first. A fix that is pushed
but not yet on his phone reads "wait for phone to connect, then update the app" and finishes by itself when the
phone connects.
Code: `server/todoimpl/errors/` (`record`, `adapters`, `sources`, `ledger`, `ticket`, `gate`, `loop`, `settle`,
`marks`), `runner/appfix.py`, `runner/phone_sched.py`. Contract: `contracts/app-error.schema.json`. The apps' side
(reporting) is each app's; kartka's is `~/src/kartka/docs/DOCS-error-reports.md`.

## The contract (`app-error.schema.json`)

A **record** is one identical error or slow wait:

| Field | Meaning |
| --- | --- |
| `app`, `repo` | the app name (`^[a-z0-9][a-z0-9_-]*$`) and the `owner/name` repo that holds the fix |
| `signature` | stable id: the same error always gets the same one (no spaces) |
| `kind` | `crash`, `ui.error`, `perf.slow`, ... |
| `message`, `top_frame?`, `detail?` | masked message, first package frame, free text (durations, route) |
| `count`, `first_seen`, `last_seen` | how often, ISO times |
| `build` | monotonic build of the newest report (Android versionCode); 0 = the source does not know it |
| `version_name?`, `open?` | the build's name; `open` false once the source marks it resolved |

A **report** is `{"version": 1, "errors": [record, ...]}`. The ticket key is `<app>:<signature>`.

## Sources: how an app plugs in

`~/.config/todoImplementer/settings.json` (`$TODOIMPL_SETTINGS`), key `error_sources`: a list of sources
(`contract` `source`): `{app, repo, adapter, path, resolve?, build?}`.

- `adapter` `kartka` maps kartka's `state.json` (`signatures[id]`: type, kinds, sample, count, first, last,
  `resolved`; open = not resolved). kartka's file has no build id today, so `build` is the first of
  `build`/`versionCode` on the entry or its sample, else 0. `perf.*` entries are not uploaded by kartka yet; slow
  waits need that side first.
- `adapter` `contract` reads a report file as is. **Any app plugs in by writing
  `~/.local/state/app-errors/<app>.json`**: every `*.json` there is a contract source with no hooks (set
  `$TODOIMPL_ERROR_STATE_ROOT` to move `~/.local/state`).
- Absent key = the default list: kartka (`~/.local/state/kartka-errors/state.json`, resolve
  `~/src/kartka/tools/errors/run.sh resolve {signature}`, build `git -C {repo_dir} rev-list --count {commit}`,
  because kartka's versionCode is the commit count). `[]` turns the default off.
- `resolve` and `build` are argv lists (no shell). `{signature}`, `{repo_dir}`, `{commit}` are replaced and a leading
  `~/` is the home directory. `resolve` closes the error at its origin; `build` prints the build that holds a pushed
  commit. A broken source file is logged and skipped; the other sources go on.

## The loop (`errors/loop.py`, tick 60 s, started with the server)

Each tick: (1) `settle` (below), (2) each open record gets its ticket, (3) at most ONE card starts.

**Ticket.** One `## ` part of the repo's note, made in-process by `NewTaskService.create` (no HTTP endpoint, no
CSRF), filed `low`: the todo app keeps the higher of the note's and the new part's priority, so a ticket never
raises the priority kuhy gave the note. Because kuhy's rule is one card per repo (`DOCS-repotask.md`), the part sits on the repo's card
`<sha1(repo)[:8]>-0`, it is not a card of its own. Title `Fix <app>: <kind> <message, 80 chars> [<sig8>]` (the sig
keeps two errors from sharing a title: the twin refusal). Body, in order: the goal ("Fix this error / bring this
wait under 1 s without breaking existing behaviour. Do not ask kuhy anything; take recommended answers."), a
`done:` line (it spares the Spec stage, which would ask kuhy), error, top frame, detail, build, `Seen: Nx, first,
last`, and last the identity line `Error-Signature: <app>:<signature>`. Message text is flattened to one line and
backticks become quotes, so an error cannot split the note.

**Merged tickets (T2408).** The board merges similar notes by itself (`DOCS-merge.md`). The combined card carries each member's full text, so the `Error-Signature:` line survives; `ticket.find` matches it there, the `Seen:` line is rewritten in place and no second ticket is made.


- **Dedup** by the `Error-Signature:` line of an open part, and by the ledger (`<run root>/app-errors.json`). A lost
  ledger finds the ticket again by its line. Before any new part the todo app itself is asked, so a board that
  is not loaded yet never makes a twin; one issue under two signatures is one part, and twins made before are
  folded each tick (T2570, T2571, `DOCS-errors-dedup.md`, which also lists every source and its signatures).
- **Count.** The `Seen:` line is rewritten only when the count changed (no note spam).
- **Closed by hand.** A ticket missing from the board for two ticks (a Ship may be closing it right now) is
  forgotten, and the next report makes a new one.

**Who starts first** (`idle.py`, T2582). A ticket is the board's own when its key is `todoimplementer:*` or its
signature starts `stall-`, `slow-`, `heavy-`, `nolimit-` or ends `-stray` (`marks.board_key`); every other one is
another app's report. Each tick looks at the cards in this order: a card holding a stall (reason `stall`, no usage
gate), then a card holding any other board ticket, then cards of only other apps' reports. Such a card also waits
while any other run dir holds a run that works, is queued or paused (`spec` to `closing`, `paused_limit`,
`paused_retry`) with no error and no `Q:`/`A:` tag; a run resting on kuhy (Needs you, waiting for the phone) does
not hold it, nor does a Backlog card nobody started. Inside a card kuhy's parts still come first, then the board's,
then the reports (`repotask/lane.py`, DOCS-repotask.md), and a card of only reports counts as `low` everywhere
(the board's sort, the Start confirm, the weekly reserve).

**Routes (kuhy, 2026-11-30, T2641, `errors/route.py`).** Each ticket goes where its repo says:

| Repo | Ticket | Goes to | Model |
| --- | --- | --- | --- |
| archived (`errors/archive.py`) | any | not tracked: never filed, its ledger entry dropped, an open part closed | - |
| private (or unknown) | any | the one private note, `Tier: haiku` (`DOCS-umbrella.md`) | Haiku 5.5 |
| public | no-limit red, slow step (`slow-`), heavy build (`heavy-`) | the one free note, `Tier: free` | free models |
| public | anything else (kartka's reader waits, the board's own stalls and builds) | its repo's card, all its tickets together | Sonnet 5.5 |

Archived comes from one `gh repo list kuhyx` per 6 h; another owner's repo (Sepci0/cleanup-plate) is asked
alone; a failed answer reads "not archived" and is asked again after 10 min. Each tick `offfree.evict` drops
(`[-]`) a resting ticket child an umbrella holds but should not: a private child of the free note, a public one of
the private note, any ticket a Haiku merge put on a cross-repo umbrella (a child counts as resting when its
umbrella's drive does not run, whatever stage its state names). The loop then reads it as gone and files it
on its route; an umbrella left with nothing open closes. `offfree.archived` closes an archived repo's ticket parts.

**Model.** A run whose open parts are all tickets records `extra.ticket_model` (`repotask/ticketmodel.py`): Haiku 5.5
on a private repo, Sonnet 5.5 on a public one (none for free-model work, which takes the free route). Every turn
runs it, on the credits route too. kuhy's own pick (`model_pin`) wins; the picker presses the model before Start. A
card that also holds a kuhy or board part runs the default model until only tickets are left. A repo-less card keeps
the older rule: Sonnet when its open members are only other apps' reports.

**Start gate**, evaluated for every not-yet-started card on every tick, so a card made at 85 % starts after the
reset (`gate.py`). First that holds is the card's `reason`:

1. `weekly`: `seven_day.utilization` below 0.80, from a probe no older than the probe interval (else read now;
   `oauth.fetch`, saved for the board). No login or no `seven_day` window fails closed.
2. `credits`: the free API credits route takes a turn now (`credits.route.choose`, never `claim`).
Never free models (kuhy, 2026-11-21: "they are too dumb for it", T2445): a card over 80 % with no credits waits,
and a card holding an `Error-Signature:` line is never cheap (`runner/tier.py`). The one exception is the board's
own no-limit reds, slow steps and heavy builds on public repos (kuhy, 2026-11-29, T2623; T2641): they all sit
on one `Tier: free` umbrella, which starts with reason
`free` while a public child is open and the gateway is up (`DOCS-umbrella.md`, "`Tier: free`").

A card starts only when it has no run, or its run is `shipped` (the next cycle: a cycle never starts by itself
otherwise). A card at work, shipping, failed or cancelled is left alone. At most one card starts per tick, so a
burst cannot overshoot. A ticket starts at most three times (`starts` in the ledger): a part the session never
ticks must not loop. The start is `Scheduler.start(card, auto_ship=True, extra={app_error: {reason, keys, at}})`.
The per-repo lock (`DOCS-repotask.md`) keeps a second run of the same repo (an umbrella child, an older section
run) waiting. Parts of one repo are one run; a part added while it works rides along or waits for the next cycle.

**Divergence (marker).** The mark is `state.extra.app_error`, not `state.auto_start`: `RunState.closing` is
`auto_start is not None`, so that field would turn the run into a read-only closing run. `contracts/state.schema.json`
documents `app_error`, `phone_update` and `phone_tries`.

## Ship policy: error runs ship and deploy themselves

- They answer to no one like an umbrella child (`umbrella/bounce.py`, `runner/grant.py`: `marks.unattended`): a
  `Q:` or `A:` goes back to work with the reply as the brief, red checks get five fix turns.
- When the checks are green the run ships (`stages._checks`) and deploys per the repo's `deploy:` line
  (`DOCS-landing.md`). Since 2026-11-19 (T2060) every card ships itself, so a part of kuhy's own that the session
  also ticked no longer holds the run for his click (`marks.ships_itself` only matters where a gate is held).
- After the push and the deploy, `appfix.shipped` marks the ledger entries of the ticked parts `shipped` with the
  commit and time.

## After a Ship: resolve, fixed build, reopen (`errors/settle.py`, `loop.py`)

1. `settle` runs the source's `resolve` hook for each `shipped` entry (a failing hook is retried next tick), then
   stores `state: fixed`, `fixed_build` (the `build` hook on the pushed commit; 0 when unknown or the repo is not
   cloned) and `installed_at` (the ship time: the deploy passed before the note closed).
2. A fixed error that reports again **reopens** (a new ticket that names the regression, the gate applies as for any
   error) only when it is a regression:
   - build known on both sides: `build >= fixed_build` reopens, an older build does not;
   - otherwise (kartka today): only an event whose `last_seen` is after `installed_at` reopens. The phone may send
     what it logged before the update; that is not a regression.

## Waiting for the phone (`appfix.py`, `phone_sched.py`)

A deploy that fails because the phone is away is not a failure that needs kuhy. After the failed deploy of a Ship,
`appfix.phone_wait` records `extra.phone_update` when the deploy exited 30 (`phone_deploy.sh`: phone unreachable),
or when the run is an error run and the Pixel (`23181JEGR08034`) is not in `adb devices`. The run rests `failed`
with its error text ("pushed, not deployed ..."), the push stays recorded (`pushed.json`), and
`board.status.compute` says `waiting_phone_update` (column Running, not Needs you). The card line reads "wait for
phone to connect, then update the app"; actions are Retry (deploys now) and Cancel.

`PhoneWatcher` (every 5 s, adb only while something waits) now also lists these cards (`phone_updates`). When the
Pixel attaches it restarts each one (`Scheduler.phone_update_start`): `ship()` sees its own push and only deploys
again (T1968), then closes the note and marks the ledger. Five phone waits per cycle; the sixth failure is an
ordinary one (Needs you). A new cycle forgets `app_error` and `phone_tries`.

The repo card is `failed` meanwhile, so the loop starts no other card of that repo until the update is done.

### No Pixel: the emulator (`emudeploy.py`, `phoneowed.py`, T2635)

Before that wait, a deploy that exited 30 runs once more on an emulator. This happens only when
`~/.claude/scripts/emulator_run.sh` exists (`$TODOIMPL_EMULATOR` overrides the path). `runner/emudeploy.sh`
boots an emulator for the deploy unit, waiting in the emulator queue for up to 600 s. It runs the same command
with `ADB_SERIAL=emulator-<port>`, `TODOIMPL_DEPLOY_TARGET=emulator` and both APK ABIs, then stops the
emulator. If no emulator comes up, the script exits 31.

- Green: the run counts as deployed and closes. This includes an umbrella child, which no longer fails because
  the phone is away. The evidence names the emulator and says that the Pixel was unreachable. The repo goes on
  the phone-owed list, `<root>/phone_owed.json`.
- Red, or no emulator: the deploy keeps exit 30, so the phone wait above applies as before. The tail adds what
  the emulator did.
- A deploy record is reused only for the same command, so an emulator green never stands in for the Pixel. A
  resumed Ship tries the Pixel first.

`PhoneWatcher` also polls adb while the list is not empty. When the Pixel attaches, `phoneowed.pay` deploys each
owed repo as its own deploy unit. The unit runs in `<root>/phoneowed-<owner>_<name>/wt`, a detached worktree at
origin's newest commit, using the deploy line from that commit. A green deploy drops the entry. A push that came
while the deploy ran is deployed again after it. A red deploy waits 60 s × tries before the next attempt. After
three reds with the Pixel attached, the entry moves to `given_up` with its tail, and the server log names it. A
repo whose deploy needs the real device (a device owner, for example) can read `TODOIMPL_DEPLOY_TARGET` and skip
its device-only health check on an emulator.

## The page

The server decides everything (`status`, `column`, `current`, `actions`); the page only draws. A card with tickets
carries `app_error: N` (the number of `Error-Signature:` lines in its text): an icon (`issue`) and the number, names
in `aria-label` and `title`. `waiting_phone_update` has a chip ("Waiting for phone") and the line above. Contracts:
`common.schema.json` `status` and `task_card.app_error`, mirrored in `web/src/lib/schemas-common.ts`.

## Tests

`tests/errors/` (record, adapters, sources, ledger, ticket, gate, marks, loop over the real service backend and a
fake todo MCP), `tests/runner/test_runner_ship_appfix.py` (ship, phone wait, watcher), `tests/board/
test_board_appfix.py`, `web/src/components/app-error.test.ts`; regressions T2009 to T2026
(`tests/regressions/DOCS-errors.md`). Every test runs with a temp HOME, `$TODOIMPL_HOME`,
`$TODOIMPL_ERROR_STATE_ROOT` and `$TODOIMPL_SETTINGS`: kartka's real state file is never read.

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
  Not fixed by either: `stall-buildlock` (a queued build); a closed ticket of it reopens when seen.
- A `stall-job` on a repo's own gate or test step (`check_gate_stamp.sh step <id>`, `test_shard.sh <shard>`,
  `test.sh --shard N/M`, T2450) is
  filed as `perf.slowstep` (`slow-<step>`) in `app-errors/slow-steps.json` against the card's repo, like heavy
  builds; other stalls stay todoImplementer tickets. These routed slow-step tickets are stalls too (reason `stall`).
- A stall ticket skips the usage gate and goes before every other error card (reason `stall`, "Who starts first").

## Defaults chosen (not in the brief)

- One start per tick, three starts per ticket, five phone waits per cycle, 60 s tick.
- "Waiting" for the idle rule means queued or paused runs, not Backlog or Needs-you cards: those would hold the
  reports forever. The usage gate still applies to reports on an idle board.
- A part with several `Error-Signature:` lines (a merge) is a report only when every key is another app's.
- A ticket closed by hand comes back on the next report (resolve it at the source to stop it).
- No reason adds `Tier: cheap` to a ticket, and a `Tier: cheap` line on a ticket's card is ignored (T2445).
- A failed deploy with no Pixel attached counts as "waiting for the phone" for error runs only; any run's exit 30
  counts.
- Resolve and `fixed_build` happen once the whole Ship (push, deploy, close) is done, so a fix waiting for the phone
  is not reported fixed yet.

## Heavy builds (T2424)

kuhy, 2026-11-21: three builds run at once (DOCS-turns.md), and "if we get a heavy build optimize the hell out of
it". The hold ceiling (`runner/holdceiling.py`) files every build that holds a build slot for over 60 s, once
per ticket, into `<error state>/app-errors/heavy-builds.json` (`runner/heavybuild.py`, kind `perf.heavybuild`).
The record's repo is the one of the card that ran the build (its run dir's `state.json`); the app is that repo's
name; the signature is `heavy-<tool>-<step>` (`godot --import` is `heavy-godot-import`). The errors loop makes it
a part of that repo's card: make this build finish under 60 s. A build of no known card is not filed.

A `perf.*` ticket never asks kuhy to act (2026-11-21, T2467). Its text tells the session to optimise first and
split last, and that the live check proves it by running the step timed (`ticket.PERF`). A ticked perf part the
live check only deferred goes back to the live check, not to Needs you (DOCS-repotask.md, "A ticked part needs
its own passed live row").

## Stray edits a deploy set aside (T2514)

A deploy that sets aside a board run's leftovers in kuhy's checkout (`DOCS-landing.md`, T2512) keeps a stash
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
marks its ticket shipped, so the loop never files it again (T2518; an app error closed with no commit stays open).
