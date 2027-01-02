# Umbrella notes: free workers, the free harness, coaching, the issue log

Split out of `DOCS-umbrella.md` (note format, rounds, state, card, actions).

The board runs free models with pi.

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
