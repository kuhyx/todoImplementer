# One card per repo: the transition from per-section runs and the note migration

Split out of `DOCS-repotask.md` (the card, parts, cycles and ticks, the per-repo lock, defaults, a note after the ship).

## Transition from per-section runs

Existing run dirs `<id8>-<n>` and branches `todo/<id8>-<n>` are never deleted while they hold work; a resting
run loses only its clean worktrees and landed branches (DOCS-landing.md, "A resting run frees its disk").

- `repotask/legacy.py` (`older`) decides per section card. A run still **working** (stage `spec`, `plan`, `implement`,
  `live_check`, `checks`, `shipping`, or `paused_retry`) or one that waits on a click that only its own card offers
  (`gate`: Ship; `paused_limit`: resumes by itself) is **held**: it keeps its own card with all its actions
  (a Q or A question on a working stage included), and its section is a `held` part of the repo card, left out of the
  repo run's body and plan. A repo with only held parts has no repo card yet.
- A run that has reached a **resting stage** (`failed`, `spec_wait`, `cancelled`) **folds at once**: its card goes,
  its section is an ordinary part, and the repo run's prompt names the old work (`Earlier work on [<key>]: an earlier
  run ended failed (branch todo/<key>, worktree <path>); it said: ...`) so the session reuses it. A `shipped` run
  closed its section already. Nothing is lost: the run dirs, branches and worktrees stay.
- The result: right after a deploy a repo with several runs still working shows those runs' cards; each one folds
  into the repo task as soon as it reaches `failed`, `spec_wait`, `cancelled` or ships (`gate` folds after Ship or
  Cancel). At steady state there is one card per repo.
- No section-level run starts any more: a section without a run has no card of its own (Start on its id is
  `not_found`), so the first run of any section is the repo run. A cancelled section run cannot be restarted.
- Merge suggestions ("Merge similar tasks", DOCS-merge.md) work on the open parts as sections
  (`repocards.section_cards`), unchanged.

## By itself: one note per repo

kuhy, 2026-12-23: "notes that go to the same card should be merged in todo too". `repotask/automerge.py` (`OneNote`,
one thread of the server) looks at the open notes every 30 s and folds a repo's notes into one by the rules below.
It leaves a pair for a later look while:

- either note changed in the last 5 minutes (title or body): kuhy may still be typing. A new count on a ticket's
  `Seen:` line is no such change;
- a drive or a headless turn of the repo's card uses its part keys (`Scheduler.foldable`: queued, driving, or a stage
  of `legacy.ACTIVE`). A terminal session may go on: its run learns the new keys first (`Scheduler.rekey`), so no
  part is typed into it again, and `python -m todoimpl.errors.close` still takes the old keys it was told.

Both notes are read again right before the write, under the lock every body write of the board takes
(`TodoClient.writing`). A source edited while the target was written gets its target put back. A refusal of the todo
app is logged (`folding <source> into <target> failed`) and asked again after 1 minute, then twice as long each time,
at most an hour. Each fold is one log line: `<repo>: folded note <source> into <target>`.

## By hand: `python -m todoimpl.repotask.migrate`

Dry run by default (reads only, prints the plan and counts); `--apply` writes. Needs the todo app (`TodoClient.from_env`).

## The rules

1. Open notes with a repo, minus umbrellas (the automatic note is one), are grouped per repo; a repo with more than
   one note is merged.
2. The **target** is the note with an older run in flight (its section ids must not move), else one kuhy made before
   one Claude made, else the one with the most sections, else the lowest id. Others are **sources**. A note of kuhy's
   never goes into one Claude made: the todo app can hide those.
3. A source with an older run still working or at `gate` (the same test as the board's `held`) is skipped until it
   rests (reported, never touched): moving its sections would orphan the run's branch and dir. A run that rests
   already folded, so its note is not blocked; its run dir keeps the old ids (the repo run is told where the work is).
   A source that would take the target over 15 KB (`notesize.py`) stays a second note, which takes what fits there.
4. Sections move as `## ` sections appended to the target (existing section ids stay). A note without sections becomes
   one section titled by the note, and `## ` lines in it (labels of one prompt) go one level down, so it stays one
   part. Text before the first section becomes a section titled by the note; `## [x]` sections are dropped; a
   note-level `done_check` becomes a `done_check:` line inside its section (also in a target that is a whole note or
   has one section). A `MANUAL WORK REQUIRED:` title is kept (it is a human part). The target gets the highest
   priority of the notes and the title `<repo name> todos`; what it was called before stays as its first line.
5. Order per source: append, compare the target the todo app returns and check every section arrived (fail closed),
   then `close_task(source, "merged into <target id8>")`. A rerun after a failure finds the sections already there
   (compared without whitespace differences), adds nothing twice and closes the source.
6. By hand only: a todo note that vanishes between listing and fetching (others write too) is retried.

Dry run on the real todo app (2026-11-10, read only): the first run found 1 repo with more than one note (4 notes,
3 to merge, none skipped); a few minutes later the same run found 0 (someone merged them meanwhile). 18 open repo
notes in 18 repos, 48 open parts. Live board through the new grouping: 58 cards in 27 repos; 7 repos still show more
than one card because 7 older section runs are working or shipping (they fold as they rest).
