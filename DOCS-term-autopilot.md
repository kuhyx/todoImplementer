# The automatic note's overseer

Part of `DOCS-term.md` (cards as terminal sessions).

## The automatic note runs on its own

kuhy (2026-12-14), on the automatic note resting in Finished with 30 open tickets:
"they should work like 'dark software factory': completely without me interfering with them".
It stays a terminal session ("it is ok that they are a terminal session, I asked for it").

- `term/autopilot.py` (the overseer) looks at each open automatic note every 30 s.
  - `board/autorun.py` says which note that is: an umbrella with the header line `Automatic: all`.
- Its session works, or it or a subagent wrote in the last 3 min: the overseer waits.
  - A background agent writes only `<session>/subagents/*.jsonl` (`status.last_write`).
- Its session rests (finished, needs or ended) and a box is open: Opus writes the next message.
  - It is a tool-less one-shot (`runner/oneshot.py`, kind `autopilot`).
  - It reads the open tickets, the session's last reply and its own last message.
  - The board types the message in, as Send does. An ended session resumes with it.
  - `WAIT` sends nothing: a job of the session still runs.
  - `KUHY: <what>` makes the card Needs you with that one thing. Once the session works again, the mark goes.
- A nudge after which no box closed makes the next one wait longer: 10 min, 30 min, 1 h, 3 h, then 6 h.
  - It never gives up: the card is always running or done.
- From 2027-01-04 the cap for each day can stop `term/autopilot.py`.
  - It sends no message past the cap.
  - It tells a turn at work to save its work and stop.
  - It sends `Escape` if the turn still runs after 15 min.
  - It sets `halted` when it stops a turn.
  - `term/revive.py` keeps `halted` when it starts a dead session again.
  - The card shows the time the cap lifts.
  - The cap does not stop a card on the free API credits.
  - `DOCS-tracking-allowance.md` has the rule.
- No box is open: the overseer closes the note.
  - It reads the note fresh first, so a ticket filed since is never swept up.
  - It closes only the section, then rests the card as Done does. That ends the session.
  - The next ticket starts a new note.
- Status (`board/status.py`): a resting session of the note with an open box is Working, in Running.
  - Its card line says the overseer is writing the next step, or when it sends it.
  - Permission and plan-limit waits show as for any card.
- The record lives in `extra["autopilot"]` of the run: `at`, `next`, `open`, `fruitless`, `said`, `kuhy`.
  - `Scheduler.mark` writes it under the lock the term watch writes under.
