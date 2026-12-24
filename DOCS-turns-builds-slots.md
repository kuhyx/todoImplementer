# This page shows how builds share the slots and the RAM

`DOCS-turns-builds.md` shows how a build takes a slot.

## Why the lock has three slots

We timed 108 builds on 2026-12-24.
The PC held one, two or three builds at a time.
Each build kept 81 to 84 % of its full speed.
The count of builds did not change that.
So three slots do the most work.
Two slots would do a third less.

## Each build needs free RAM too

The cards filled the RAM of the PC on 2026-12-24.
One `flutter test` split into four runs and took `10 GB`.
Three slots held three of those builds.
The board may use `18 GB`.
So a build now needs a free slot and free RAM.

- A build starts at once when no other build runs.
  This way each card gets its turn.
- A build next to a live build checks the free RAM first.
  It needs `3 GB`. A `flutter test` needs `5 GB`.
- A young build takes more RAM for `25 s`.
  The next build leaves `3 GB` free for it.
  It leaves `10 GB` free for a young `flutter test`.
  It leaves the same for each build in line in front of it.
- The PC tells the board its free RAM.
  The board's own cap can leave less. Then the build counts that.
- A card checks the RAM once more each `2 s`.
  Its message shows the free RAM and the RAM it needs.
- `flutter_parts.py` starts one run for each `2.5 GB` of free RAM.
  It starts two to four runs for a big set of tests.
- Cards read the rule in `buildlock_queue.sh` (`wait_turn`).
  The board reads the same rule in `buildqueue.py` (`_short`).
