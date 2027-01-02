# The board files its own errors

Split out of `DOCS-errors.md` (contract, sources, the loop, start gate, ship policy, settle, the page).

## The no-limit tick cuts a slow step

- The tick gives each step `60 s`.
- `errors/slowstep.py` writes the cut step to `app-errors/slow-steps.json`.
- The step has the type `perf.slowstep` and the key `slow-<step>`.
- The repo of the step gets the fix.
- The board starts this fix first.

## Heavy builds (T2424)

kuhy, 2026-11-21: three builds run at once (DOCS-turns-builds.md), and "if we get a heavy build optimize the hell out of
it". The hold ceiling (`runner/holdceiling.py`) files every build that holds a build slot for over 60 s, once
per ticket, into `<error state>/app-errors/heavy-builds.json` (`runner/heavybuild.py`, kind `perf.heavybuild`).
The record's repo is the one the build ran in (the origin of its working directory, when the board has a clone), else
the one of the card that ran it (its run dir's `state.json`); the app is that repo's name; the signature is `heavy-<tool>-<step>` (`godot --import` is `heavy-godot-import`). The errors loop makes it
a part of that repo's card: make this build finish under 60 s. A build of no known card is not filed.

The full PC can slow a build down.
Then the repo has no bug.
We set this rule on 2026-12-24.
The server checks each held build each `2 s`.
It reads how long each thread ran.
It reads how long each thread had to wait for a `CPU`, too.
The server finds both counts in `/proc/<pid>/task/<tid>/schedstat`.
This wait counts each stop by a `CPU` cap, too.
`runner/contention.py` takes this wait off the build time.
Other work can fill the `RAM` or slow the disk, too.
This wait stops the build.
The server finds the wait for `RAM` in `memory.pressure` (the `full` line).
It finds the wait for a disk in the state of each thread.
The state `D` shows this wait.
The code takes the long one of the two waits off.
The log shows it as `stalled_s` (`RAM`) or `disk_s` (disk).
A build can fill a `RAM` limit of its own.
A build can read and write much data, too.
Then the code does not blame other work.
`/proc/<pid>/io` shows how much data the build moved.
`/sys/block/<disk>/stat` shows how much data all work moved.
The code blames other work only if that work moves much data.
So the board knows how long the build needs with no other work.
A build can fill each `CPU` with its own threads.
Then the code does not blame other work.
The server writes each count to `$TODOIMPL_HOME/held-meters.json` at each check.
`runner/heldsave.py` reads that file when a new server starts.
So the new server keeps each count.
The board can miss more than `15 s` when the server starts.
Then the code blames the build for that time.

- The repo gets a bug if its build needs `60 s` with no other work.
- It gets the bug too if other work cost less than `1 s`.
- The `Detail` line shows the `CPU` time, the wait, and the `load`.
- Else the board adds one count to its own `pc-overloaded` bug.
- All repos share this bug, and it asks for less work on the PC.
- An app window that froze while the PC stood still adds a count, too.
- `errors/overload.py` adds up the counts of all apps.
- The board adds one line to `$TODOIMPL_HOME/heavy-builds.jsonl` for each build past `60 s`.
- The line gives the build a `verdict`, `slow` or `overload`.

The disk, the net, or `RAM` can hold a build up.
The board counts that wait as the build's own time.

## Stray edits a deploy set aside (T2514)

A deploy that sets aside a board run's leftovers in kuhy's checkout (T2512; Ship and its deploy went in Step 3, `DOCS-landing.md`, "Since Step 3") keeps a stash
(`todoimpl-stray-<card>-<ts>`) and `<run>/deploy/stray-<ts>.patch`, untracked files included. `runner/stray.py`
then asks whether origin already holds that work: the stash merged into the incoming ref (base: the commit it was
made on) leaves origin's tree as is, and each untracked file is on origin with the same content. Yes: nothing to
do, the close evidence says "origin already holds them". No, or git cannot tell (a failed `ls-tree`, no origin branch, a patch `git stash show` could not write, which
then names the stash; T2518): the work is filed as kind
`work.stray` (signature `<sha256(patch)[:12]>-stray`, the same patch counts again) in
`<error state>/app-errors/stray-work.json` against the deploy's repo. The errors loop makes it a part of that
repo's card under the usual start gate. Its text (`ticket.STRAY_GOAL`) tells the session to read the stash in its
own worktree, land what is useful and drop the rest, never touch the stash in kuhy's checkout, and ask kuhy
nothing; "none of it is worth landing, because ..." counts as done: Ship closes such a part with no commit and
marks its ticket shipped, so the loop never files it again (T2518; an app error closed with no commit stays open, no-limit reds and heavy builds aside: T2665).
