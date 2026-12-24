# Turns: model, effort, session, time limit, retries

Claude-usage rules of one turn (kuhy's yardstick: claude.dev, which Claude model to build with, 2026-11-09: Opus medium by default, verify and report work on Sonnet, classification on Haiku; when a model falls short, first a way to check its work, then more effort, then a bigger model; code, not a model, picks the model). Sessions and the full-setup rule: `DOCS-spec.md`, "Sessions". Code: `server/todoimpl/runner/{claude,prompting,turn,turnhost,launch,retry,oneshot}.py`.

The Haiku one-shots (merge classifier, lesson drafter) are minimal: `runner/oneshot.py` gives them no settings
sources (so no hooks, plugins or rules), MCP servers, skills or tools, `--effort low` and a scratch cwd, reads both
shapes of `--output-format json` (one object, or the event array of claude 2.1), and appends cost and tokens to
`<root>/oneshot-usage.jsonl`, which `/api/usage` adds to `cost.total_usd` (`cost.oneshot_usd`).

Per-turn knobs (`runner/claude.py`): model by role (`ROLE_MODELS`), `--effort` by role (`ROLE_EFFORT`: high, the
classifier low; kuhy 2026-11-27, T2615: every card role runs the newest Sonnet at high effort unpinned, Opus only when kuhy picks it); the credit spec passes it to the SDK. The **live check is its own role**
`live_check` (Sonnet, high): verify-and-report work in a fresh session seeded from `handoff_summary` (plan text in
the prompt, not twice), so it never resumes the implementer's transcript and pays no cache write on it. Its session is dropped
whenever the implementer worked since (entering from `implement`); the checklist redo, the phone nudge and an `R:`
continue resume it. Every prompt names plan.md by path, new session or resumed (kuhy, 2026-11-28; `Situation` `resume`,
`runner/prompting.py`). `result.json` records `model`, `wanted_model` and `effort`; when the
credits route runs a role on a lesser model than it wanted (every credit turn runs the `credits_model` setting, default the newest Sonnet; a Sonnet role on Opus is no hold) the feed says so and
`state.extra.credit_downgrade[role]` holds `{wanted, ran}`.

The live check runs every phone check itself (T2522): taps, ratings, screenshots and timing measured on the
device happen on its own Pixel slot or the emulator, never as an ask for kuhy, even for a criterion marked
`(kuhy)` (`prompts/phone.py` `LIVE_WORK`, `DOCS-asks.md`). An ask of phone work only that outlived its two
send-backs is no rest either (T2523): implement goes on to a fresh live check, a live check settles its report into
a fix turn, and that turn carries the phone note.

A turn has a wall-clock limit: `$TODOIMPL_TURN_TIMEOUT` seconds (default 4 h, above a manager round with coaching).
The limit travels in `<stem>.invoke.json`, so the turn host enforces it across a server restart: SIGTERM, then
SIGKILL, `timeout: true` in the exit record, the reason in the stderr log; the run then retries like a crash.
A turn idle after its result is ended (T1991, `runner/idle.py`) once its stream was silent for 10 min and no shell
was seen below claude (looked for every 1 s) for the last 60 s. The 60 s let claude take a finished job's notice
(it takes 0.1 s, at most 5.5 s over 237 notices); without them a job that ran past 10 min had claude stopped the
instant its shell left, and the notice was lost (T2194). The next turn starts within 1 s of the stop.
A server-side API error (5xx, overloaded) is retried at most `retry.MAX_API_RETRIES` (12) times on the ladder of
`DOCS-resilience.md` (about 4 h); after that the run rests in `failed` with "Gave up after N automatic retries:
<reason>". Waits that kuhy's rules keep unbounded stay so: a lost connection (an outage), the todo app and the live
follow-up note (`retry.later` is uncapped; DOCS-resilience, DOCS-spec Q4). A bare `API Error` or `timed out` is no
longer transient: it takes the crash path (3 tries, then Needs you).

Not changed on purpose: every role on credits runs the `credits_model` setting (the newest Sonnet since 2026-11-27, T2615; Opus 2026-11-15 to 11-27; Sonnet before, kuhy 2026-11-08).

## kuhy's model pick (T2215-T2220)

kuhy can pin a card to a model (2026-11-19, "run it on claude fable 5.2"): a Send-to-Claude note that is a whole
model command, or the task detail's model picker (`POST /api/task/<id>/model {model}`, relay kind `task_model`).
Code: `server/todoimpl/modelpick.py` (names, plain regex, no LLM), `runner/modelswitch.py`.

**Always the newest model** (kuhy, 2026-12-22, 21b9c44a-0: "afaik opus 5.6 is available, todo implementer
hardcodes those models, i would always want to use newest ones"): no id is hardcoded past `modelfeed.BUILTIN`
(Fable 5.2, Opus 5.6, Sonnet 5.6, Haiku 5.5 on 2026-12-22). `server/todoimpl/modelfeed.py` reads
`GET /v1/models` with his API key (no tokens) on a server daemon thread every 6 h (10 min after a failed fetch) into
`<run root>/models.json`; `newest(family)` is the highest version that file or `BUILTIN` names, so a stale or missing
file never goes below the built-in ids. Every role model, the picker (`modelpick.models()`, `default_model()`), the
credits model, the hold's Sonnet, the ticket and rescue models ask it; `modelpick.resolve` and `modelfeed.upgrade`
run an old pin or setting (`claude-opus-5-5`) on its family's newest. Every claude launch (a board turn, a one-shot, a terminal or phone session) passes `--model modelfeed.cli(model)`: a role alias (`sonnet`, `haiku`) or an old id becomes the newest id, so no turn runs what the installed CLI's alias still points at; the board itself keeps the aliases. The contracts take any `claude-<family>-<n>[-<m>]`
id; the web new-session picker and the app's new-session sheet take the board's model choices (built-in list until a
board loads), and both label any family id as the server does (`claude-opus-5-6` is "Opus 5.6"). Prices
(`tokens/prices`) fall back to the family's price for an id they do not list.

An **effort picker** sits beside it (kuhy, 2026-12-20, b5c887e4-0: 'wth is "model: done"??? It should allow me to
choose model and effort here'): action `effort`, choices low, medium, high, xhigh, max (claude 2.1.353 `--effort`),
`POST /api/task/<id>/effort {effort}` (`default` drops the pin), relay kind `task_effort`. Code: `effortpick.py`,
`runner/effortswitch.py`. Unpinned it presses the level his `~/.claude/settings.json` gives the model
(`term/effort.py`: `modelSettings.<model>.effortLevel`, else `effortLevel`, else high), noted `default`; `/api/task`
`effort` is that pressed value. Before Start a pick is saved (`<run dir>/effort.json`, moved into
`state.extra.effort_pin` at Start) and the session starts `claude --effort <level>` (the credit REPL: the SDK's
`effort`). On a live terminal session it types `/effort <level>`, which switches at once with no dialog but also
saves the level into his settings; `term/keys.effort` puts his `effortLevel` and `modelSettings` back once it wrote.
The credit REPL reconnects its SDK client on the session at the new level (the SDK has no setter).
Both pickers show beside a refused Start too (a usage limit, a missing done line or repo): they used to need an
enabled Start, so the bar kept only the last click's note ("Model: done"). Only MANUAL WORK cards have none. A pick's
note now names what it set ("Effort: max").

A **temporary default** for ALL cards can replace his settings' one for some hours: DOCS-turns-override.md.

- Names: the newest of each family (below), with or without `claude` and the version ("fable", "rerun on opus",
  "use sonnet 5.6", "on haiku"); a version of the newest's major at or below it ("opus 5.5" with 5.6 out) names the
  newest; `default` drops the pin. A note with any other words or version is an ordinary note, except one that
  starts with a run / rerun / switch command and a separator ("run it on fable 5.2. Try bolder logos", T2221): it
  pins the model and the rest reaches the rerun session as kuhy's note.
- The pin (`state.extra.model_pin`) wins over the role, tier, research and escalation models and over
  `credits_model` on the credit route, until kuhy names another model or `default`; effort stays the role's.
- The card's current stage runs again on the pick. A live turn is cut and its session resumed with
  `--resume <id> --model <pin>` (claude 2.1.328 switches a resumed session's model; probed 2026-11-19).
- The picker is the one place a card shows its model (T2477: no label in the drawer, card sheet or detail page).
  It presses the pin, else the model the latest turn ran on (`state.extra.last_model`), else the default, the newest Sonnet,
  and has no Default button: the default model's button carries an inline `default` note (choice `note`, T2470).
  The note word `default` still drops the pin.
- Before Start (T2478): every card with an enabled Start or Restart (Backlog, Cancelled, a startable Yours card,
  a repo card between cycles) offers the picker, never a manual card. A pick only saves: a card with no run keeps it
  in `<run dir>/pin.json` (`runner/prepin.py`), a resting run in its pin. The next Start, from any source (click,
  errors loop, merge, handoff, triage), takes it and runs every turn on it; with no pick the roles run unpinned.

Three builds at a time (the machine-wide build lock, shims, build tuning): `DOCS-turns-builds.md`. Lean MCP (T1986),
a python user site of its own (T2495) and a lean first call (2026-11-28): `DOCS-turns-lean.md`.

## Silent turns: the watchdog (T2195-T2199)

kuhy's rule (2026-11-19): a running card whose last real action (a tool call or result, model output) is over
1 min old is suspicious; over 5 min it is fixed at once. A `tool_progress` heartbeat (every 30 s while a tool
runs) and a rate-limit notice are no action; nothing makes a session look alive, and no bare timeout kills a
healthy wait. Code: `runner/watchdog.py` (the follower's side), `runner/deadwait.py` and `runner/deadrules.py`.

- The follower keeps the time of the last real line in `<stem>.real` (a deploy or restart keeps the count).
  Past 1 min it judges the turn's jobs every 5 s: each shell below claude with its processes, and each of the
  card's transient units beside its turn unit in `todoimpl.slice` (`bgwait.mine`: cwd in the run dir or
  `TODOIMPL_BUILD_CARD`). A handful of /proc and cgroup reads; no fork.
- Healthy: a place in the build lock's queue, a process (no shell, sleep or poll tool) whose CPU rose since
  the last look, or an event wait (`gh run watch`, `systemd-run --wait`, `inotifywait`, a blocking `flock`).
- Dead: (a) `pgrep -f <pattern>` whose pattern matches no command line but the loop's own and its
  ancestors' (kartka, 22 min on a card already shipped); (b) no CPU for 2 min with every process asleep in a
  pipe read, a futex or a wait for a child (b11.sh, a background job inside `$(...)`, 21 min holding the
  build lock); (c) it names another card that is done, or whose turn is gone and that is not shipping.
  Anything else is unknown.
- The card's line (`state.extra.silent`, server-computed) gains the age in minutes past 1 min, and the job's
  command when no T2124 wait names it: `⏳ <job> 3m`. Past 5 min, `🚨` marks a card with no healthy job and
  `💀` a dead one.
- Past 5 min a dead job is stopped once: its unit (`systemctl --user stop`), else its processes (SIGTERM, only
  those whose start time is still the judged one). The reason goes to the job's stderr (the tool's output,
  read when it returns), the card's feed (an error line) and the inbox (the next turn, as Send to Claude).
- The standing prompt carries the wait rules (`standing.WAITS`): event waits, no self-matching `pgrep -f`, no
  background job inside `$(...)`, no `flock -n` polling or when_free.sh, no wait on another card, no periodic
  "still waiting" output. The self-resume note (T2104) asks for one event wait, no sleep loop.

## Context cap (T2363-T2369)

kuhy's order (2026-11-20, after sessions reached 1.22 M tokens and $212 of spend sat above 300 k): a board session
never grows past a token cap. kuhy's order of 2026-11-28 (cache reads were 3/4 of the cost of 740 k sessions) added a
call cap and halved the default. Both are settings of `~/.config/todoImplementer/settings.json` (`$TODOIMPL_SETTINGS`):
`ctx_cap_tokens` (default 150000) and `call_cap` (default 150; one call = one main-thread assistant message id, summed
in `sessions[role].calls` over the turns of one session id). `0` = off; `$TODOIMPL_CTX_CAP` and `$TODOIMPL_CALL_CAP`
beat the file. Code: `runner/ctxcap.py`; the hook is `StreamParser.on_context`, set in `turn._consume` for both routes
(plan CLI and credit SDK print the same stream). Reaching either cap arms the stop; it fires once no tool call is in
flight (`ctxcap.Meter`, `StreamParser.on_idle`), so after the current tool result, never mid-call. The cut then takes the
reseed path below; a call-cap cut says "call cap" in the seed line.

- Meter: each main-thread assistant event gives input + cache creation + cache read tokens; an event with a
  `parent_tool_use_id` (a subagent) and output tokens are not counted. It reads each turn's own stream, so a session
  that was already running at deploy is cut on its first event over the cap. A context at the cap counts.
- At the cap the turn is stopped through the normal stop (`handle.stop`) and the same stage goes on at once with the
  role's session dropped: the prompt is the handoff summary (`session.handoff_summary`, built from files) plus a
  `(runner)` line: the previous session was stopped at the context cap, uncommitted work may sit in the worktree,
  check `git status` and `git log`. The seed stays on the role until one of its turns finishes.
- Not a failure: `ctxcap.mark` and `go_on` run before the failure path, so `retries`, `crash_retries` and
  `kill_retries` stay as they were, no backoff is added and the card never rests on kuhy. The cut turn's empty
  reply does not replace `last_reply`.
- State: `sessions[role].context_tokens` (latest main-thread context of its last turn), top-level `ctx_reseeds`
  (role -> cuts), and `context_tokens` in each turn's `result.json`. While a role's seed is pending,
  `ctx_fresh[role]` = `{tokens, cap, streak}`; `ctx_hit` only lives between the stop and `mark`. No feed line, no
  banner, no notification; the journal has one `context cap:` line per cut.
- Loop guard: a role cut `MAX_STREAK` (8) times in a row without a finished turn is left alone until one finishes
  (a cap below a fresh session's own start would otherwise respawn for ever).
