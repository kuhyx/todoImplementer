# Turns: a temporary default model and effort for every card

Part of DOCS-turns.md ("kuhy's model pick").

A **temporary default** (kuhy, 2026-12-24, 4789e9db-0: "temporarily override default model and effort level for ALL
tasks including automatic ones") sets one model and/or effort for every card, for some hours or until turned off.
Order: the card's own pin, then the override, then his `~/.claude/settings.json`; off, both halves are the usual
ones. It is `run_override` `{model, effort, until}` in `~/.config/todoImplementer/settings.json` (`runoverride.py`):
past `until`, or with an `until` that is no number, it reads as off. `POST /api/settings/run-override
{model, effort, hours}` sets it (`default` leaves a half as usual, both turn it off; no `hours` means no end, as the
phone's RTDB drops nulls), relay kind `run_override`, and the board's `run_override` shows it with the choices. The
button on the board's top strip opens the sheet. Every start and resume of a card's session asks
`runoverride.runs_on`. A live session is switched by the next message the board sends it (`term/runon.py`): `/model`
and `/effort` go first, only when it rests (finished or needs him) with an empty input box, never mid-turn, at a
dialog or behind a draft; it goes back the same way once the override ends. `<run dir>/run-on.json` holds what the
session was last given, `run-on.repl` marks a credit REPL session, whose usual model is `credits_model`; a REPL that
hands over to the plan takes what the card runs on then. One-shot calls (the classifier, the overseer's own Opus
call) are untouched.

## The sheet names the model of a card with no pick

- The sheet shows the model that a card has with no pick.
  The first chip of the row shows the name.
  The board reads it from `~/.claude/settings.json`.
  The board sends it as `usual`.

## The board can plan a push (`runpush.py`)

- kuhy set this rule on 2026-12-24.
  The board must use `50 %` of the week.
  The `2x` deal sets the end date.
  The push gives each card `opus 5.6` and `xhigh`, or more.
  The end of the push gives each card its old model.
- `runpush.plan` writes the push to `run_push` in the same file.
  The push has the keys `from`, `until`, `model`, `effort` and `goal`.
  The `goal` is a share of the week, so `0.5` means half.
- The time in `until` ends the push.
  The `goal` can end it first.
  The limit probe reads the use each `5 min`, and it writes `reached`.
  The probe skips the old week.
- The pick on the card beats the push.
  The pick in the sheet beats the push too.
  A pick in the sheet ends a live push for good.
  The push keeps `fable` or `max` if kuhy set it.
- The push starts no card.
  The board needs work to hit the `goal`.
- Each PC has its own file.
  You must plan the push on both.
