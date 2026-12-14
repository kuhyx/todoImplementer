# todoImplementer spec

Contract for every part. JSON shapes are in `contracts/*.schema.json` (JSON Schema 2020-12); this file says what
they mean. Lessons from the predecessor are in `DOCS-lessons.md`.

kuhy's decisions Q1-Q17 (store, stages, clicks, sessions, board, phone, repo rules): `DOCS-spec-decisions.md`.

## Stage machine

Since 2026-12-14 (plan Step 3) every card runs as a Claude Code terminal session: Start puts it at stage `term`
and it rests there until Done or Cancel; its status comes from the session (`DOCS-term.md`, "What the card shows").
The table below is the old pipeline, which runs only for a card the run root's `term.on` does not name.

`stage` is written only by the runner into state.json. `spec_wait`, `failed`, `paused_limit` and `cancelled` are
resting stages; the rest are work stages. "auto" = no click; "click" = kuhy. Closing runs: `DOCS-autoclose.md`.

| From | To | Trigger | Kind |
|---|---|---|---|
| (no run) | spec | Start, note lacks done_check | click |
| (no run) | plan | Start, note has done_check | click |
| spec | spec_wait | reply carries open questions or tag Q/A | auto |
| spec_wait | spec | spec-answers saved, Claude re-checks | click |
| spec_wait | plan | spec-ok, every question answered | click |
| plan | implement | plan.md written with acceptance criteria | auto |
| implement | live_check | implementer's turn ends with tag D and its self-check | auto |
| live_check | checks | report written (what was run, what was seen per criterion) | auto |
| live_check | implement | report says a criterion is not met, fix attempt left (max 1) | auto |
| checks | shipping | all checks green (no rest at `gate` since T2060) | auto |
| checks | implement | checks red, fix attempt left (max 2) | auto |
| checks | failed | checks still red after the attempts | auto |
| shipping | shipped | push + close_task done (no diff with auto_ship: close_task only) | auto |
| shipping | failed | rebase conflict, red recheck, push refused | auto |
| any work stage | paused_limit | plan limit seen; `resume_at` = resetsAt | auto |
| paused_limit | stage before | `resume_at` passed | auto |
| any non-final (final = shipped, closed, cancelled, done_manually) | cancelled | cancel (stops the session, keeps the run dir) | click |
| failed, cancelled | plan/spec | start again | click |
| live_check or checks with `error`, or failed | implement | send (kuhy's note; error cleared) | click |

A work stage reply ends with a status tag line: `Q:` or `A:` makes the task Needs you (stored in `last_tag`), `D:`
continues, `R:` means still running. Implement prompts begin with `override` after Spec OK so the spec gate of
kuhy's hooks does not turn them into a grilling round. Spawned sessions set `CLAUDE_AUTO_CONTINUE=0`.

## Single status per task

`board.status.compute(task, run, live, limit_until)` returns exactly one; the page only displays it. Order of rules,
first match wins:

| # | Rule | Status | Column |
|---|---|---|---|
| 1 | todo status done, or stage shipped or closed | done | done |
| 1a | stage done_manually (the Done manually click, or the note was marked done in the todo app: `DOCS-manual.md`) | done_manually | done |
| 1b | todo status abandoned, or stage cancelled (Cancel abandons the note when no other section is open) | cancelled | done |
| 2 | no run and repo null | yours | backlog |
| 3 | no run | backlog | backlog |
| 6 | stage failed, or `error` set, or `last_tag` in Q/A while not live, or stage spec_wait | needs_you | needs_you |
| 7 | stage shipping (or a legacy `gate`) | shipping | running |
| 8 | stage paused_limit, or limit active and not live | paused_limit | running |
| 9 | work stage and live | working | running |
| 10 | work stage, not live | queued | running |

`needs.kind` explains rule 6: spec_questions (unanswered cards), spec_ok (all answered), claude_question (tag Q),
claude_action (tag A, names the action), permission (`DOCS-spec-selfheal.md`), checks_failed, run_failed
(crash, push refused), handed_to_you (a run whose assignee Claude switched to human, with a stated need). The card's `current` line says
what is happening ("live_check", "waiting to start"); `stage` is never turned into extra badges.

## Actions

Server-computed per card as `{id, label, enabled, reason}`; a disabled action always carries its reason; the page never
decides. `start` enabled when status is backlog or cancelled, the note has a repo, and no usage limit holds (free
credits taking over is no hold; a MANUAL WORK REQUIRED title is human work: disabled; board `slots` is just `{used}`);
`spec-answers` when a question is open; `spec-ok` when every question is answered; `send` while a session exists and the
stage is not final (`shipped`, `closed`, `cancelled`, `done_manually`), including `failed` and stalled runs but never a closing run; `cancel` on any status whose stage is not final; `lesson-approve`
when a lesson is drafted; `copy-resume` (carries `value`, no POST) when a session id exists; `go`, `copy-fix` (carries `value`, no POST) and `rerun` on a permission block (`DOCS-spec-selfheal.md`); `wont` on Backlog, Cancelled, Yours and Needs you (DOCS-repotask.md); `done-manually` on every status but the two Done ones, with confirm, disabled while shipping (DOCS-manual.md).
No `ship`, `close` or `auto_ship` option is offered (T2060); Start, Retry and Hand back send `{}`.

Permission blocks heal themselves: `DOCS-spec-selfheal.md`.

## Endpoints

GET `/version`, `/pair`, `/api/board`, `/api/task/<item-id>`, `/api/usage`, `/api/live?id=<item-id>` (SSE); POST
`/api/task/<item-id>/{start,spec-answers,spec-ok,send,ship,close,cancel,lesson-approve,go,rerun,wont,done-manually}`, `/api/settings/credits-fallback`, `/api/pair`. Shapes: `version`, `pair`, `board`,
`task`, `usage`, `live`, `requests` (one def per POST), `response` (all POSTs). Cross-file refs use each schema's
`$id` (`https://todoimplementer.local/contracts/<file>`); load every file into one registry
(`scripts/contract_lib.py` in Python, `ajv.addSchema` in web). POSTs need `X-Todoimpl-Token` and a same-origin
`Origin`. The server stamps the build id into `index.html` and `/version`; the page reloads when it changes.

## Cards are items

A note's `## ` sections are its items (`todo_mcp/items.py`); a note without sections is one item. A repo is ONE card
(1 repo = 1 task): its open sections are the parts of one run, id `<repo hash8>-0` (`DOCS-repotask.md`); a section card
`<note id8>-<index>` lasts only for a run begun before. Closing an item marks `## [x]` + `closed:`; the note closes last.

## Run-dir layout

`<root>/<item id>/` (item id = `<note id8>-<index>`, below) with root `$TODOIMPL_HOME` or `~/.cache/todoImplementer`:

- `state.json` atomic (tmp + os.replace under flock); `plan.md`; `questions.json` (spec cards)
- `<role>-<epoch>.stream.jsonl` raw stream-json of each turn, in the run dir itself; `<role>-<epoch>.result.json`
  its `result` event, written after claude exits (a stream without it is a killed turn: resume it with a kill note);
  `.exit.json` (code, written by the turn host), `.stderr.log`, `.fed` (feed offset), and `turn.pid` (see `DOCS-spec-selfheal.md`, Turns)
- `evidence/` check output logs and live-check screenshots (`live_check.shots` paths are relative to the run dir)
- `logs/checks-<epoch>.log`, `live_check.md` (the report), `self_check.json`
- `limit-until` (one epoch; shared in the root), `credits-exhausted`, `overage-alert.json`, `<stem>.route`
- the worktree is `<root>/<item id>/wt` on branch `todo/<item id>`; Ship removes it. A closing run has none.

## Sessions

Every work session (spec, plan, implement, live_check, manager) runs with kuhy's full setup: his `~/.claude` rules,
skills, hooks, agents and the target repo's project memory. MCP is lean, not his full set (T1986, `DOCS-turns-lean.md`):
only the Haiku one-shots (merge classifier, lesson drafter) also drop settings, hooks and tools (`DOCS-turns.md`). without a session policy `git push` is denied with `--disallowedTools`; with one they land their own work (DOCS-landing.md). A resumed
session's `total_cost_usd` is cumulative, so the runner stores the latest value rather than adding turns. Turn model, effort, live-check role, time limit, retry cap: `DOCS-turns.md`.

A Ship failure (conflict, red recheck, push refused) sets stage `failed` with `error`; the Send click reopens the
task at `implement`, keeping the session. Sessions get `CLAUDE_AUTO_CONTINUE=0`.

Turns outlive the server (T1817) and phone criteria test themselves: `DOCS-spec-selfheal.md`.

## Token usage (CHANGE 4)

The token-usage tracker lives in this repo, no longer in its three old homes. Layout: `server/todoimpl/tokens/` (ingest, store, analysis, audit, prices), `server/todoimpl/tokens_api/` (routes under
`/api/tokens/*`, registered by the http layer), `mcp/` (stdio MCP server with the old tool names, calling `127.0.0.1:8786/api/tokens`), and the web pages `web/src/pages/usage*.astro` with
`web/src/usage/`. The SQLite DB stays at `~/data/token-dashboard/tokens.sqlite` with no migration; tests use temp DBs only and never touch the real one. Ingest runs as `python -m
todoimpl.tokens.ingest --budget 45` (a unit file in `deploy/`, not installed). The join: a run's session ids give cost per item, repo and stage. The old code is removed only after kuhy confirms parity
(the new API's answers equal the old `:8760/api/tokens` answers on the real DB, read-only, for the main endpoints).

## Autonomy metrics (CHANGE 5)

`GET /api/usage` carries `autonomy` (`contracts/autonomy.schema.json`), shown on the usage page tab Autonomy. Four metrics, each with value, target, direction and a per-ISO-week series; Ship is not an
intervention.

- `done_unassisted` (up, target 100 %): finished cards (shipping, Done) with no recorded intervention.
- `permission_asks` (down, 0): A: turns whose line asks for a permission or approval (`usage/asks.py`).
- `questions_asked` (down, 0): spec question cards plus the questions of free Q: turns.
- `criteria_failed` (down, 0): open plus deferred criteria of a settled live check (`extra.partial`, else the report).

Interventions are appended to `<run dir>/interventions.jsonl` by the service when an action is accepted (`start`, `retry`, `spec_answers`, `spec_ok`, `send`, `cancel`; any new kuhy click, such as
`go`, calls `usage.interventions.record`). Cards without that file are backfilled from answers, Spec OK, Send notes and Q:/A: turns; restarts, cancels and `go` clicks before the record cannot be
recovered.

## Manual sessions (CHANGE 6)

The Sessions tab of control-panel lives here, first as the page `/sessions`, now as session cards on the board (DOCS-term.md, "His own sessions"; the phone app keeps its list), backend `server/todoimpl/sessions/` plus `http/sessions.py`, contract `contracts/sessions.schema.json`: kuhy's hand-started Claude Code sessions (headless `sdk-cli`/`sdk-py` runs hidden), status from the reply's tag line, resume (terminator via `systemd-run`, a copy button on a phone), mark done (shared `~/.claude/session-status.json`) and delete (to `~/.claude/projects-trash`); the POSTs sit behind the Ship guard (Origin + CSRF). Details, parity and decisions: `DOCS-sessions.md`.
