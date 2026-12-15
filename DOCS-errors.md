# App errors become self-fixing tickets

kuhy's rule (2026-11-17): every app error, and every wait the user sees for more than 1 s, is reported by the app,
becomes ONE ticket per identical error, and the board works on it with no questions until it is fixed, shipped and
deployed. kuhy's rule (2026-11-27, T2582): other apps' reports have the lowest priority. Their card starts by
itself only when no other run works, is queued or paused, and only while weekly Claude usage is under 80 % or free
credits are ready; it runs on Haiku 5.5 (Sonnet until T2647); a Start click of kuhy's starts it at any time. The board's own tickets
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
  `~/.local/state/app-errors/<app>.json`**: every `*.json` there is a contract source (set
  `$TODOIMPL_ERROR_STATE_ROOT` to move `~/.local/state`). Its resolve hook is `app-errors resolve <app>
  {signature}` when `app-errors` is on PATH, else none; `kartka.json` also gets the build hook
  `git -C {repo_dir} rev-list --count {commit}`, because kartka's versionCode is the commit count.
- Absent key = the default list: kartka (`~/.local/state/kartka-errors/state.json`, resolve
  `~/src/kartka/tools/errors/run.sh resolve {signature}`, same build hook), only while that `run.sh` exists:
  kartka e9a020f retired it for the shared ingest, so today the default list is empty. `[]` turns it off.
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
- **Count.** The `Seen:` line is rewritten only when the count changed, and never on a note over 15 KB (T2669).
- **Closed by hand.** A ticket missing from the board for two ticks (a Ship may be closing it right now) is
  forgotten, and the next report makes a new one.

**Who starts first** (`idle.py`, T2582). A ticket is the board's own when its key is `todoimplementer:*` or its
signature starts `stall-`, `slow-`, `heavy-`, `nolimit-` or ends `-stray` (`marks.board_key`); every other one is
another app's report. Each tick looks at the cards in this order: a card holding a stall (reason `stall`, no usage
gate), then a card holding any other board ticket, then cards of only other apps' reports. Such a card also waits
while any other run dir holds a run that works, is queued or paused (`spec` to `shipping`, `paused_limit`,
`paused_retry`) with no error and no `Q:`/`A:` tag; a run resting on kuhy (Needs you, waiting for the phone) does
not hold it, nor does a Backlog card nobody started. Inside a card kuhy's parts still come first, then the board's,
then the reports (`repotask/lane.py`, DOCS-repotask.md), and a card of only reports counts as `low` everywhere
(the board's sort, the Start confirm, the weekly reserve).

**Routes (kuhy, 2026-11-30, T2641, `errors/route.py`).** Each ticket goes where its repo says:

| Repo | Ticket | Goes to | Model |
| --- | --- | --- | --- |
| archived (`errors/archive.py`) | any | not tracked: never filed, its ledger entry dropped, an open part closed | - |
| private (or unknown) | any | the one private note, `Tier: haiku` (`DOCS-umbrella-onenote.md`) | Haiku 5.5 |
| public | no-limit red, slow step (`slow-`), heavy build (`heavy-`) | the one free note, `Tier: free` | free models |
| public | anything else (kartka's reader waits, the board's own stalls and builds) | its repo's card, all its tickets together | Haiku 5.5 (T2647); an app's slow wait `perf.slow` Sonnet 5.5 (T2663) |

Archived comes from one `gh repo list kuhyx` per 6 h; another owner's repo (Sepci0/cleanup-plate) is asked
alone; a failed answer (no network at boot) reads "not archived" and is asked again after 10 min, never
held for the 6 h (T2664). Each tick `offfree.evict` drops
(`[-]`) a resting ticket child an umbrella holds but should not: a private child of the free note, a public one of
the private note, any ticket a Haiku merge put on a cross-repo umbrella (a child counts as resting when its
umbrella's drive does not run, whatever stage its state names). The loop then reads it as gone and files it
on its route; an umbrella left with nothing open closes. `offfree.archived` closes an archived repo's ticket parts.

**Model.** A run whose open parts are all tickets records `extra.ticket_model` (`repotask/ticketmodel.py`): Haiku 5.5
on every repo (kuhy, 2026-12-04, T2647: "only automatic tickets" go to Haiku; a public repo's ran on Sonnet 5.5
before; none for free-model work, which takes the free route). An app's slow wait (`Error: perf.slow: ...`) runs
on Sonnet 5.5 instead, private or public, and one such open part puts the whole run on it (kuhy, 2026-12-05, T2663:
"perf.slow issues should be fixed with sonnet"; `perf.slowstep`, `perf.heavybuild` and `perf.stall` keep their
routes); another owner's repo still runs Opus 5.5 (T2659). Every turn
runs it, on the credits route too. kuhy's own pick (`model_pin`) wins; the picker presses the model before Start. A
card that also holds a kuhy or board part runs the default model until only tickets are left. A repo-less card keeps
the older rule: Haiku when its open members are only other apps' reports.

**Start gate**, evaluated for every not-yet-started card on every tick, so a card made at 85 % starts after the
reset (`gate.py`). First that holds is the card's `reason`:

1. `weekly`: `seven_day.utilization` below 0.80, from a probe no older than the probe interval (else read now;
   `oauth.fetch`, saved for the board). No login or no `seven_day` window fails closed.
2. `credits`: the free API credits route takes a turn now (`credits.route.choose`, never `claim`).
Never free models (kuhy, 2026-11-21: "they are too dumb for it", T2445): a card over 80 % with no credits waits,
and a card holding an `Error-Signature:` line is never cheap (`runner/tier.py`). The one exception is the board's
own no-limit reds, slow steps and heavy builds on public repos (kuhy, 2026-11-29, T2623; T2641): they all sit
on one `Tier: free` umbrella, which starts with reason
`free` while a public child is open and the gateway is up (`DOCS-umbrella-onenote.md`, "`Tier: free`").

A card starts only when it has no run, or its run is `shipped` (the next cycle: a cycle never starts by itself
otherwise). A card at work, shipping, failed or cancelled is left alone. At most one card starts per tick, so a
burst cannot overshoot. A ticket starts at most three times (`starts` in the ledger): a part the session never
ticks must not loop. The start is `Scheduler.start(card, auto_ship=True, extra={app_error: {reason, keys, at}})`.
The per-repo lock (`DOCS-repotask.md`) keeps a second run of the same repo (an umbrella child, an older section
run) waiting. Parts of one repo are one run; a part added while it works rides along or waits for the next cycle.

**Marker.** The mark is `state.extra.app_error`. `contracts/state.schema.json` documents `app_error`, `phone_update` and `phone_tries`.

## request.app: a change asked for from inside an app

kuhy, 2026-12-15 (tutor feedback `...4X9F`): "Make the tutor be able to replace how app works too". The tutor
writes each change its learner asks for as one record of `~/.local/state/app-errors/tutor-requests.json`, kind
`request.app` (tutor `tutor/app_change.py`): the change in `message`, his own words in `detail`. The loop files it
like any other report, and kuhy chose that it also runs, ships and deploys itself. Its part says `Build`, not
`Fix`, and gets its own goal and done line (`ticket.REQUEST_GOAL`, `REQUEST_DONE`): no "fix only this error"
scope, and the session acts on his words only as a change to that app. The record never changes after, so a
shipped request is never reopened.

## Ship policy: error runs ship and deploy themselves

- They answer to no one like an umbrella child (`umbrella/bounce.py`, `runner/grant.py`: `marks.unattended`): a
  `Q:` or `A:` goes back to work with the reply as the brief, red checks get five fix turns.
- When the checks are green the run ships (`stages._checks`) and deploys per the repo's `deploy:` line
  (`DOCS-landing.md`, "Since Step 3"). Since 2026-11-19 (T2060) every card ships itself, so a part of kuhy's own that the session
  also ticked no longer holds the run for his click (`marks.ships_itself` only matters where a gate is held).
- After the push and the deploy, `appfix.shipped` marks the ledger entries of the ticked parts `shipped` with the
  commit and time. With no commit only stray work (T2518), no-limit reds (`<app>:nolimit-...`) and heavy builds
  (`<app>:heavy-...`, T2665) count: one whose live check found it fine has nothing to commit, and the no-limit
  runner or the build slot reports it again if it happens again (a sighting after the ship reopens it). Any other error closed with no commit stays open and is filed again.

## After a Ship: resolve, fixed build, reopen (`errors/settle.py`, `loop.py`)

`errors/shipmark.py` marks a closed `ticket` as `shipped` now (see DOCS-term.md).

1. `settle` runs the source's `resolve` hook for each `shipped` entry (a failing hook is retried next tick), then
   stores `state: fixed`, `fixed_build` (the `build` hook on the pushed commit; 0 when unknown or the repo is not
   cloned) and `installed_at` (the ship time: the deploy passed before the note closed).
2. A fixed error that reports again **reopens** (a new ticket that names the regression, the gate applies as for any
   error) only when it is a regression:
   - build known on both sides: `build >= fixed_build` reopens, an older build does not;
   - otherwise (kartka today): only an event whose `last_seen` is after `installed_at` reopens. The phone may send
     what it logged before the update; that is not a regression.

The phone watcher (a fix waited for the Pixel or an emulator, T2635) went in Step 3: the session installs the app.

## The page

The server decides everything (`status`, `column`, `current`, `actions`); the page only draws. A card with tickets
carries `app_error: N` (the number of `Error-Signature:` lines in its text): an icon (`issue`) and the number, names
in `aria-label` and `title`. `waiting_phone_update` has a chip ("Waiting for phone"). Contracts:
`common.schema.json` `status` and `task_card.app_error`, mirrored in `web/src/lib/schemas-common.ts`.

## Tests

`tests/errors/` (record, adapters, sources, ledger, ticket, gate, marks, loop over the real service backend and a
fake todo MCP), `tests/runner/test_runner_ship_appfix.py` (ship, phone wait, watcher), `tests/board/
test_board_appfix.py`, `web/src/components/app-error.test.ts`; regressions T2009 to T2026
(`tests/regressions/DOCS-errors-t1-t2450.md`; newer rows in `DOCS-errors.md` and its range files there). Every
test runs with a temp HOME, `$TODOIMPL_HOME`, `$TODOIMPL_ERROR_STATE_ROOT` and `$TODOIMPL_SETTINGS`: kartka's real
state file is never read.

The board's own tickets: stalls (T2402, T2403), heavy builds (T2424) and stray edits a deploy set aside (T2514): `DOCS-errors-stalls.md`.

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
