# The board checks that free turns did the work

kuhy set this rule on 2026-12-07, after card `3f9de200-0`.
On that card the free models read files and ticked the part as done.
They said `D:`, but they wrote no code.
The live check found no code and asked kuhy with `A:`.

## The tick script wants to see the work first

- The tick script checks the tree for a change since the base.
- With no change, it does not mark the part done.
- The check sees a commit, an edit or a new file as a change.
- It skips files that `.gitignore` lists.
- A part with no code to write takes `done <key> --no-code "<why>"`.
- The script writes that why to `parts-done.json`, in the `no_code` map.
- When git fails, the script lets the tick through.
- `repotask/change.py` and `repotask/files.py` hold the code.

## Claude takes back free work that fails

Before a live check, the board checks the last work turn.
It skips the live check when all three of these hold:

- the free models ran that turn,
- no part has a `--no-code` note,
- the tree shows no change.

- The board then drops the ticks.
- It sends the card back to the work stage.
- A live check can fail a row of free work.
- Then the board sends the card back too.
- Both paths set the `free_no_work` mark on the run.
- Both drop the free sessions, since Claude can not pick them up.
- With that mark, the run's turns skip the free route for good.
- They use the plan or the API, or they wait for one.
- The live check prompt now wants a `- [ ]` row for such work.
- It tells the check never to end on `A:` for that.
- `runner/nowork.py` holds the code; `stages.py`, `live.py` and `chain.py` call it.
