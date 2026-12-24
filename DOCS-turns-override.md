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
