# Priority, the Backlog order and the Start confirm

T2583. Who goes first inside a card and in the queue (kuhy's parts, then the board's, then other apps'
reports): `DOCS-repotask.md`, "Parts" (T2580, T2581); other apps' reports: `DOCS-errors.md` (T2582).

kuhy, 2026-11-27: "change tasks priority; tasks in backlog ordered by priority; starting a task with lower priority
than at least one task still in backlog pops a modal asking if they are sure".

- Every open card offers the `priority` action (`board/prioaction.py`): choices high, medium, low, `value` the card's
  priority. `POST /api/task/<id>/priority {priority}` (relay kind `task_priority`) sets it on every note behind the
  card that holds an open part of kuhy's or the board's (`service/priorities.py`); a plain card is its one note. A card
  of only other apps' reports offers it disabled ("always run last; Start runs them now").
- Backlog is one list on the page and in the app: priority first (high, medium, low), then kuhy's cards before the
  board's and other apps' at the same priority (`lane`); the picked sort only breaks ties. Other columns keep it.
- An enabled Start of a card while a Backlog card of higher priority waits carries `waits: {id, title, priority}`
  (`board/outrank.py`, the highest such card), on the board and in the task detail. The page opens a modal
  ("Start anyway?", that card's priority glyph and title; Back, Start anyway); the app opens a dialog with the same
  card and glyph buttons. Nothing is sent until kuhy confirms; the server itself never refuses such a Start.

## The picked sort (kuhy, 2026-12-24, 4789e9db-0)

`app/lib/model/board_view.dart`, `sortTiles`. In every column but Backlog the picked sort orders cards and kuhy's own
sessions as one list; none groups by repo (the repo filter does that). A session counts as medium priority and as
free. Letter case does not count in A-Z. A new sort starts on page 1. In Done and Running nothing needs effort, so
Least effort gives the Priority order there.

The `Done` tab puts the last done card on top (kuhy, 2026-12-29).
`ViewState.sortOf` does this until he picks a sort.
His pick then sets each tab.
`http/still.py` does the same.

## The note check on Start (kuhy, 2026-11-28)

`board/precheck.py`, no LLM, run inside `board/actions.py` so the card's Start and the POST refusal share one reason.
A first Start (not Restart, Retry or Hand back) is disabled with the reason when the note has no done line
(`Done:`, `Done when`, `Done means`, `Success:`, `Verify:`, `Acceptance:`, `Goal:` at a line start, or a `- [ ]` line; a
`done_check` on the card or a part counts; so does a prompt's `## done` or `## verify` heading), or the body is over
15 KB of UTF-8 (`notesize.py`, T2647), or a card has over 30 open parts.
The repo check is the existing one (`repo ... not found`); a repo-less note passes it because Start routes it to triage.
Exempt from the done-line rule: `created_by` claude, umbrellas, error tickets and token optimizations
(`Error-Signature:`, `Reset-Key:`) and repo-less notes labelled `research`. Size applies to every card.
When the done line is what blocks Start, the card also offers `done-when` ("Done when"; kuhy, 2026-12-15,
56478566-0: "if the card is missing something it should show me the input for this something first"). The web
drawer shows it as an input above the pickers, and the app sheet shows it as a text field. Both ask "Start needs a
done line: how will you tell this is done?", and a tap on the refused Start focuses the input (kuhy, 2026-12-20:
"did NOT inform me about it and worst yet did not just give me the input"). Save posts
`{text}` to `POST /api/task/<card>/done-when` (relay kind `task_done_when`). The server adds `Done: <text>` to the
card's text, or to its first open part on a repo card, through `TodoClient.edit_section`
(`PartEditService.add_done`). The card shows the change at once, so Start is enabled in the same reply.
This replaces T2647's "Add done line" button, which the 2026-12-14 drawer rewrite dropped. That button also
needed an editable part, which a repo-less note does not have.
A refused action in the web drawer stays clickable (`aria-disabled`, dashed): a click writes `<label>: <reason>` in
the bar's note and posts nothing (kuhy, 2026-12-20, af6bcade-0: "I click start but nothing happens ... no error is
shown"; a disabled button looked like the others and its reason was only a hover title). `Goal:` joined the done
lines then: his note ended in "goal: i see in google calendar ...". The app's action bar already shows the reason on
a tap.
