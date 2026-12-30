# Each card has a short name

kuhy made this wish on 2026-12-30 (`1de3f57c-0`).
A card on the board showed his long text with the end cut off.
Some cards showed just the name of a repo.
Now each card has a name of 8 words at most.

## The card shows a short name

- `title` keeps the full text.
  The card shows it after a click.
- A card with a session hides the full text.
  kuhy made this wish on 2026-12-22.
  The eye button shows the text.
  The `more` button shows the eye button.
- `short` keeps the short name (`contracts/common.schema.json`).
  The board drops `short` when `title` has 8 words at most.
- A repo card takes the name of its live task.
  A count tells the rest, like `Fix the login +3 more`.
- A card never shows just the name of its repo.
- Two repos can get the same task.
  Then the card puts the repo first, like `kartka: Fit main screens`.
  The small line does not show the repo again.
- A session gets a short name too.
- The board calls a note with just an image `Picture without text`.

The app shows the short name on the board.
The phone shows it on the home screen.
`http/still.py` shows it too.
An old app shows the full text.

## Haiku writes the short name

`service/shorttitles.py` holds the code.
`board/short.py` picks the task.

- The board keeps a name of 3 to 8 words.
- Haiku writes a new name for each long text.
  It writes a new name for a file name or an error code too.
  One call takes 25 texts.
  All 413 cards cost `$0.01` on 2026-12-30.
- The board shows a new card at once.
  The card shows the first words of its text for some seconds.
- `<run root>/short-titles.json` keeps the names.
  So a done card keeps its name.
- The board drops a name of more than 8 words.
  It asks Haiku again after 1 minute.
  Then it waits 2 minutes, then 4, and at most a day.
- The board waits 10 minutes after a failed call.

`tests/service/test_shorttitles.py` tests the board.
`app/test/ui/done_tile_test.dart` tests the app.
