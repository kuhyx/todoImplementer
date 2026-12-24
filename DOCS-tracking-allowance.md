# The board has a cap for each day

This doc sets how much of the week the board may use each day.

- kuhy set a cap for each day on 2026-11-28.
  The week starts at `seven_day.resets_at - 7 d`; day `N` rounds the days gone up.
  By day `N` the board may use the share of days `1..N`, in all.
  Past that cap no card starts a plan turn, high ones too.
  `chain._hold` stops a chain at work before its next turn.
  The cap lifts when the next day starts, and it beats the `90 %` hold.
- The cap stops the board's own cards again from 2027-01-04 01:00.
  On 2026-12-24 kuhy said he wants this.
  The code did not check the cap after 2026-12-14.
  `hold.AUTO_FROM` holds the date.
  `runpush.py` has the same date for its end.
  `hold.auto_waits` tells the board if the cap stops its own work now.
  `errors/gate.py` asks it before it starts a card.
  `runner/resetwatch.py` asks it before it starts a card.
  `term/autopilot.py` asks it before it sends a message.
  The board can still use the free API credits past the cap.
  `term/autopilot.py` also asks it when a turn is at work.
  The board then tells the card to save its work and stop.
  The board stops the turn if it still runs after 15 min.
  The board does not stop a turn kuhy starts past the cap.
  The card shows the time the cap lifts.
  The cap also stops a `stall` card.
- No board hold stops a card kuhy asked for.
  On 2026-12-14 kuhy said he wants such cards to start at once.
  He wrote the note of such a card, and its `created_by` says `kuhy`.
  This cap does not hold it, and `90 %` and `95 %` do not hold it.
  As in his own shell, just the plan limit stops it.
  The board may build one note from his notes, and that note counts too.
  The board made that note (`created_by` `claude`), but its lane is `kuhy`.
  Lane `kuhy` means the text has no `Error-Signature:` or `Reset-Key:` line.
  Start and each drive write the mark to `<run dir>/own.json` (`repotask/files.mark_own`).
  A child card reads the mark and rank of its top card (`files.card_dir`).
  The board holds no phone or page turn of his hand-run sessions (`sessions/sendguard.gate`).
- Each day of the week adds `19 %` of the week.
  The days `Tue`, `Wed` and `Thu` add half that.
  kuhy chose this on 2026-12-07.
  The week counts as `5.5` days, and `ceil(100 / 5.5)` gives `19`.
  When the week starts on `Fri`, the board may use `19, 38, 57, 76, 85.5, 95, 100 %`.

## The free models only when Claude is out

- kuhy set this on 2026-12-13, after card `c96b7ce5-0` ran on `free-best` all evening at `45 %` of the week.
- A soft hold is the cap for each day or the `90 %` hold. Under one, a card that would go to the free models
  takes the plan instead, and its turn runs on Sonnet 5.5 (`hold.capped`, `turn._launch`). Haiku stays Haiku.
- A card that cannot go free still waits under a soft hold, as before.
- The `95 %` reserve and the plan limit still send a public card to the free models. So does a `Tier: free` note.
