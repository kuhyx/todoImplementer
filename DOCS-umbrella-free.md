# Umbrella notes: free workers, the free harness, coaching, the issue log

Split out of `DOCS-umbrella.md` (note format, rounds, state, card, actions).

## Free workers: one command, hooks off

Raw `claude-free -p <task>` (gone since utils 241f84c) loaded kuhy's whole `~/.claude`; its spec gate answered a fully specified task with a
`❓` grilling round and no edit. Workers are therefore started only through
`python -m todoimpl.runner.freeworker <worktree> <prompt file> <log> [--issues <run dir>] [--child kuhyx/<repo>]`
(`freeworker.command()` gives the shell prefix; the prompts name it, never a raw free-model CLI). It runs the free harness (below) with
`policy.HOOKS_OFF`, `--permission-mode bypassPermissions`, `--disallowedTools` for `git push`, and the fixed
preamble "You are a non-interactive worker...never ask questions, never run a spec gate". stdout and stderr go to
the log. Success is the **worktree diff**, never the turn's `subtype: success`: exit 0 = the worktree changed, 3 = no
edit, 4 = no free harness, 5 = killed by a signal on all 3 attempts (`DOCS-resilience.md`; each attempt is a line of `<run dir>/free-workers.jsonl`). A turn with no diff and a `❓` round logs `spec-gate grilling instead of work` (phase
`start`). The single-note cheap tier (`prompts/tier.py`) uses the same command.

### The free harness: pi (T2624)

`freegate.harness()` is the one lookup for every free turn (the board's `free` route, `freeroute.build`, and the
worker above): `python runner/piturn.py` when pi is (`$TODOIMPL_PI`, PATH, else the newest `~/.nvm` install: the server's PATH has
no nvm), else none, and with none there is no free route at all (`freeok`'s probe), so no turn dies on `execvp`. `claude-free` used to come first; it is gone (utils 241f84c, 2026-12-19).
`$TODOIMPL_FREE_CLAUDE` still names a binary to use instead of pi, but only the tests set it (a fake `claude`).
`piturn.py` takes the same Claude argv and runs `pi --mode rpc` on OmniRoute's `free-best` (a per-run `pi-agent`
config, the key passed by env, none of kuhy's pi extensions or skills). It writes Claude's `stream-json` back
(`pistream.py`: init with the session id, assistant and tool-result lines, partial text, one `result`), steers each
later stdin `user` line (a peer message) into the running turn and replays it with its `uuid`, keeps sessions in
`<run dir>/pi-sessions` (`--resume <unknown id>` answers Claude's "No conversation found"), and refuses a
non-public repo itself. The extension `runner/pi/board.ts` adds what pi lacks: the turn's `Bash(...)` deny rules,
the Bash timeout cap, the peer server's `run_job` tool, and the shared-cache guard (`pi/guard.ts`, T2673: no `rm` of
`~/.pub-cache`, `~/.gradle`, `~/.cache/flutter` and the like; T2675: no `git config user.name|user.email <value>`,
which a worktree writes into kuhy's checkout; Claude turns get both from `hooks/cache_guard.py`). `--output-format text` prints only the answer (the
worker's log). The feed's turn line names the harness (`through pi`).

**Every free request fits 32K tokens (T2631).** OmniRoute caps `free-best` at its smallest member, and free models
with a 32K input window are welcome in it (the gateway floor, utils `_gw_combo.MIN_CONTEXT`, is 32,000). pi is told a
32,000-token window with 8,192 kept for the answer (`piturn.WINDOW`, `ANSWER`) and compacts against it between
prompts. Inside a turn `runner/pi/fit.ts` cuts in code, with no model call: each tool result keeps its head and tail,
12,000 characters in all, and before each request the oldest tool results are emptied (then old long texts and
tool-call arguments cut) until the messages fit the window less the answer, the tools and the system prompt, counted
at 3 characters a token. The task and the newest 4 messages stay. Still over (a resumed session of 300+ messages),
the tail's results are clipped to 3,000 characters, then the oldest whole messages after the task go behind one note,
never a tool result without its call (T2670). The board's own share stays small too
(`piturn.lean`): a prompt line of 40+ characters said once already is dropped (a repo card repeats each ticket's
boiler lines per part), and AGENTS.md / CLAUDE.md over 6,000 characters are named in the prompt instead of loaded.
Measured 2026-11-29: first requests run 2.8K to 9K tokens.

**Waiting is code.** A worker marks itself beside its log: `<log>.pid` while it runs, `<log>.exit` (its exit code)
when it is over (`runner/workerwait.py`; starting on a log drops an old `.exit`). The manager does not poll with
Bash calls (each was a full model round trip): it runs `<worker command> wait <log> <log> ...` with the Bash tool
timeout at 600000. That blocks in code until every worker has exited or 540 s passed, and prints one line per worker
(`<log>: exit=<code> <last words>`, `running`, `lost` for a worker that died with no exit record, `not started` after 30 s without a pid file), then
`all N workers finished` (exit 0) or `K of N still running: call wait again` (exit 6). The model is called again
only to read a result, diagnose and coach; a coached rerun uses a new log name.

## Coaching: the manager fixes the cause, not the work

kuhy, 2026-11-10: in round 1 of 2d0704cd a free worker read the title "Focus Guard" as a proper noun, answered "no
changes needed" (exit 3), and the manager simply did the rework itself. That teaches the tier nothing. Both
managers (`prompts/umbrella.py`, `prompts/tier.py`; text in `prompts/coach.py`) are told: when a worker fails,
declines, misreads or leaves a bad diff, **DIAGNOSE** why (worker log, `git diff`), fix the cause and run the
freeworker command again: rewrite or clarify the worker prompt, add the missing context (rules of the
`textgate-rework` and `textgate` skills, scan output, exact files and lines, a worked example) or split the task
smaller. Up to 3 coached attempts per child; each is one issue line with phase `prompt` (symptom = what the worker got
wrong, action = what changed in the prompt or context). Only then may the manager finish itself (`fixed`) or
`escalate`. Never the edits first.

- `coached <n>`: the free worker finished after n coached retries. The server warns in the feed when a free child
  is reported `fixed` with fewer than 3 `prompt` lines since the round began (`issues.coaching`).
- **Textgate children carry the rules.** The worker has no skill context, so `task.md` of a child whose text or
  title mentions textgate or text-free starts with `coach.TEXTGATE_RULES` (condensed from the two skills: a name
  shown in the UI is chrome, "proper noun" is no excuse, a scan item the gate still lists must change; only OS-level
  labels keep the app name). The single-note cheap tier gets the same rules in the manager addendum.

## Issue log: everything that goes wrong with the free models

`<run dir>/free-issues.jsonl`, one JSON line per problem:
`{ts, child, phase (start|edit|tool-call|permission|checks|output|prompt|killed), model, symptom (<=500 chars), action, fixed}`.

- The manager is told to append a line for every problem and for every child it reports `fixed` (the worker log
  names the answering model). The server checks after the manager turn: a `fixed` child with no line since the round
  began gets a feed line `<repo>: reported fixed with no line in free-issues.jsonl`.
- The server writes what it sees itself: gateway probe failures (timeout, HTTP code) at round start
  (`freegate.Verdict.detail`), and the worker command's own findings.
- The single-note cheap tier gets the same file in its run dir (the manager addendum names it; a dead gateway is
  logged by `tiering.plan_turn`).
- `GET /api/task/<id>/issues` returns the raw file (`application/x-ndjson`, empty when there is none; 404 for an
  unknown task). The drawer links it and shows the count per child as icon plus number.
