# Done manually, both ways (T2064, T2065)

kuhy, 2026-11-19: a "done manually" click moves a card to Done with no Claude turn and marks its notes done in the
todo app; a note marked done in the todo app moves its card to Done on its own. Status `done_manually`, stage
`done_manually`, action `done-manually`: told apart from `shipped`. Code: `service/dropping.py` (click),
`runner/stopping.py` (stop and rest), `service/notedone.py` (the other direction), `service/view.py` (`done_manually`).

## The click: `POST /api/task/<card>/done-manually`

Offered on every card that is not Done or Done manually, as one tap with no confirm (glyph `done_all`; kuhy,
2026-12-22: "requires me to hold it and is not instant, it should trigger and process within 100ms"). The app
closes the sheet and draws the card in Done at the tap (`model/done_now.dart`) until the PC's board shows it there;
a refusal puts it back and shows the error glyph.
Disabled while the run is `shipping` ("shipping cannot be stopped"): a push in flight is never cut. In order:

1. Close every note the card covers, through the todo MCP's `close_task` (the path Ship uses, `close_item`): the
   repo card's parts but a held one (a held part has its own card; manual parts count), or the
   card's one section. A section is marked `## [x]`, a note closes with its last section, an umbrella note closes
   whole. Any refusal stops here, before the run is touched.
2. Stop the run without a turn: a queued run leaves the queue, a live drive is cancelled, a turn no drive follows
   is stopped. Nothing is abandoned (Cancel would reopen the note as abandoned) and no `claude` starts.
3. Rest the run at stage `done_manually`. A live drive saves the state it loaded when its cancel lands, so the click
   writes `<run dir>/done-manually.json` first and `Scheduler.after_drive` sets the stage once the drive ended
   (`Scheduler.after_recover` settles a file a restart cut). A card with no run gets a run dir with only this stage:
   it is the memory that keeps the Done card (`ClosedNotes`, also for a repo task).

Nothing is pushed or deployed; clean worktrees go, unpushed branches stay (DOCS-landing.md, "A resting run
frees its disk"). A repo task whose parts reappear (a new part) is Backlog again
like after a shipped cycle (`status.CYCLE_ENDS`); Start begins the next cycle, and Done manually works on that
card again (a card already shipped or done manually with no part left is refused). The click is an intervention
(`interventions.jsonl`, kind `done_manually`).

## A Done card names its work

kuhy made this wish on 2026-12-30 (`ec42c854-0`).

- `service/donetitle.py` gives the card the name of its first task.
- More tasks add a count, like `Fix the login +3 more`.
- The board shows that name in 8 words at most (`DOCS-short-titles.md`).
- `repocards._order` picks the first task.
- The click keeps the task names in `run.extra["done_tasks"]`.
  The next run drops them.
- An old card has no such list, so it reads `parts.json`.
  A card that Ship closed takes just the tasks with a tick.
- `item.title` keeps the name of the note.
  The todo client needs that name for its check.
- The small line shows the repo.
- The `done_all` mark takes the place of the words.
- The app gives the card its new name at the tap.
  `model/done_now.dart` holds that code.
- `http/still.py` draws the same name, line, and mark.

## A message wakes a Done card

kuhy made this wish on 2026-12-24 (`21b9c44a-0`).

- A Done card keeps the Send button while its transcript is on disk (`board/reopened.py`).
- `runner/reopen.py` holds the code.
- `Scheduler.send` calls it, and so does a model note with text.

Send takes these steps:

1. The board lets the `reap` of the card end first.
2. It makes the worktree again if `reap` took it.
   If that fails, the card stays in Done and shows him the error.
3. It drops `done_word_at` from `term.json`, as that word would close the card at once.
4. It sets the stage to `term` and sets `run.extra["reopened"]`.
5. It starts the old session with his text as the next prompt.

The todo app keeps the note closed.
The mark does the rest:

- `ClosedNotes` keeps the card on the board.
- `status.compute` reads the session, not the note.
- `NoteDoneWatcher` skips the card.
- `done-manually` and `cancel` both put the card back in Done.
- `cancel` does not touch the note.
- The card does not show `wont`.

A card with no transcript on disk shows no Send.

## The other direction: a note done in the todo app

The todo app lists open notes only, so a done note used to leave the board (a run on it went on). `NoteDoneWatcher`
(its own thread, 2 s, after each cache refresh) finds the cards that left the board and asks `get_task` per note;
`done` (or a `## [x]` section) counts, `abandoned` does not.

- Candidates: cards of the previous snapshot that are gone, and run dirs with no card and a live-ish stage (so a
  restart loses nothing). A failed run an open note still names is a part of the repo card: left alone. A repo
  task whose last cycle shipped and whose new parts are then done by hand is rested the same way.
- A single-note card goes to Done manually and its session stops (the same `Scheduler.done_manually`). A card with
  parts loses a part when its note is done; once every part is done it goes to Done manually. A part never stops
  the run.
- Never touched: a run that is `shipping`, a note this process closed itself (`TodoClient.closed_here`:
  Ship, merge, migrate, the API key monitor), a note or section closed as `merged into <id>`, a failed
  refresh. Notes are never reopened or deleted.
  - `closed_here` is empty after a restart. Until 2026-12-23 a deploy so ended the running terminals of three cards
    kuhy had merged into an umbrella two hours before.
- Asked at most 10 cards per tick; a card whose note is still open is asked again after 60 s; an unanswered one
  is retried at the next snapshot. Cards of the snapshot before a restart that closed meanwhile are only found
  when they have a run dir.
