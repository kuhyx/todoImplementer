# Sessions land their own work: done means deployed, and Ship failures Claude can fix

Split out of `DOCS-landing.md` (grant, backstop, where a repo lives, rebase, ship by itself, the gate, Ship, reap).

## Done means deployed (kuhy, 2026-11-11; `runner/deploy.py`, `runner/deployhost.py`, T1960-T1962, T1964-T1970)

A change is not done until it is installed, released and deployed everywhere it runs. After a successful push (and on
the "session already pushed" path) and before the note closes, Ship runs the repo's deploy. A close with no code change
(nothing pushed) deploys nothing.

- **Declaration.** The repo's CLAUDE.md, Commands section, has a bullet ``- deploy: `<command>` `` (same shape as
  `- run: ...`). Ship reads it from the worktree at the pushed HEAD (`git show HEAD:CLAUDE.md`, first match outside
  code fences), never from `~/src/<repo>`. The command runs in the worktree through `capped.sh` (4 GiB, 20 % CPU) and
  must be idempotent and exit non-zero unless its own health check passes. A repo where nothing runs or installs
  anywhere says so with ``- deploy: none (<why>)`` (T2342, `runner/deployline.py`): a reason is required, no unit
  starts, and the evidence reads ``deploy `none (<why>)` exit 0: nothing to deploy``.
- **Where it runs.** Like the pre-push gate (`DOCS-landing.md`, "The board runs the gate before Ship"), as its own transient unit `todoimpl-deploy-<card>`
  (`systemd-run --user --collect`, `RuntimeMaxSec` 4 h), one at a time with gates (the `gate.lock` flock). The host
  kills the command after 1800 s and writes `<run dir>/deploy/exit.json` (`commit`, `ok`, `exit`, `command`, `tail`,
  `log`); the server only waits for that file. A green record for the same commit is reused, a unit still running is
  waited for, a red or missing one starts again. Tests swap `deploy._run`; with `TODOIMPL_TURN_LAUNCH=direct` the host
  is a detached child.
- **Outcomes**, all `NeedsYouError` kind `run_failed` (no schema change), the note open and the worktree kept:
  `pushed, not deployed: <repo> declares no deploy: command in CLAUDE.md`;
  `pushed, not deployed: deploy failed (exit N): <tail>` (also `timed out`); a success adds
  ``deploy `<command>` exit 0:`` and its tail to the close evidence.
- **Retry never pushes twice.** After the push Ship writes `<run dir>/pushed.json` (commit, time, the green check
  results). Retry on a "pushed, not deployed" failure goes straight back to Ship (no gate click); Ship sees the record
  matches HEAD and origin has it, skips squash, push and checks, and deploys again. The evidence then says "Shipped
  <sha>" as for a first-time push. Any drive but Ship (a note from kuhy sends the run back to implement) drops the
  record first, so new work is squashed and pushed as usual (T1970); after every deploy the worktree is reset to HEAD
  and cleaned (`git reset --hard`, `git clean -fd`), so build leftovers never reach a later squash.
- **A restart mid-Ship** (todoImplementer's own deploy restarts the server; T1988): recovery queues every run found in
  `shipping` again, no click and no Needs you. Ship is idempotent at each cut point: before the push it squashes and
  pushes; after the push, before `pushed.json`, it recognises the push on origin (`_landed`) and goes on to the checks
  and the deploy; mid-deploy it adopts the running unit or its record; after the deploy it reuses the green record and
  closes (closing a closed note overwrites the evidence); a rebase the restart cut half way (`<run dir>/rebasing`) is
  aborted first. The first 2 resumes per click go on at once (`ship_resumes`, reset by Ship and Retry); each later one
  rests one retry-ladder step in `paused_retry` and goes on (T2510): a restart is never kuhy's. Deploys of
  todoImplementer restarted the server 3 times in 80 s on 2026-11-22. A card or child an older server failed "Ship
  was interrupted by a restart ..." (also with `failed_stage` `gate`) revives into `shipping` at server start
  (T2517); Retry on that text also goes straight back to `shipping`. An umbrella child is resumed the same way, and a child found in `shipping` takes
  its repo's lock with `force` (it was already working): it never queues behind another run of the repo, so a restart
  cannot burn a resume while the Ship waits (T2463).
- **Deploy into kuhy's checkout (T2007).** A deploy that starts with `git -C ~/src/<repo> pull --ff-only` fails when
  that checkout has uncommitted edits at paths the push changed (git: "would be overwritten by merge", tracked or
  untracked). `runner/deployheal.py` reads that text from the failed record only. If every blocking file already equals
  the incoming content (a session wrote the same change there) and the index holds nothing of kuhy's (a staged edit of
  his counts as his), it restores them (tracked: back to HEAD; untracked: removed) and deploys again at once. A git
  failure while healing (his own git holds a lock) waits the same way. Strays a board run left (free workers, 2026-11-21)
  are set aside: every file blocking the pull, one equal to origin too (T2518), once all rested 30 min
  (`deployheal.QUIET`), or at once when they are exactly a card's recorded edits (`srcguard.owner`, T2515; the
  card is named). The board writes `<run>/deploy/stray-<ts>.patch`, stashes them (`git stash push -u -m
  todoimpl-stray-<card>-<ts> -- <files>`), deploys and names both in the close evidence (T2512); work origin lacks
  becomes a part of the repo's card (`DOCS-errors-stalls.md`, "Stray edits", T2514). Dirty files the pull does not touch
  stay (dufs-cloud, book-guard 2026-11-23: the deploy's own build output). Fresher edits are touched by nothing: the
  run rests in `paused_retry` ("deploy waits: edits in ~/src/<repo> block the pull (<file>)"), 12 ladder waits
  (`shipfix.MAX_DEPLOY_WAITS`), the resumed Ship only redeploys (`pushed.json`). A git failure past the ladder
  is Needs you with one step: "run `git -C <checkout> stash push -u -m todoimpl-<card> -- <files>`, then Retry",
  shown whole on the umbrella card (T2509); the child revives once those files are clean (T2511). A deploy refusing
  a dirty checkout itself ("<checkout> is dirty") counts every dirty file (T2507). Build-lock wait lines are no cause (T2508).
- **Diverged checkout (T2671).** When kuhy's clean `~/src/<repo>` holds his own unpushed commits and origin moved on, the
  pull fails "Diverging branches can't be fast-forwarded". `runner/deploydiverge.py` fetches, rebases his commits onto
  the upstream (kept on top, never pushed) and deploys once more. A dirty tree or a conflict (rebase aborted) is left
  as it was and the deploy fails as before.
- **The phone gets the CI release before done (T2686, `runner/apkrelease.py`, `apkhost.py`, `apkworkflow.py`).**
  kuhy, 2026-12-07: "for me done means installed and deployed on phone/target device". diet-guard's deploy updates
  only the PC; its APK comes from CI, so its card read done while the Pixel kept an old build. When a workflow in
  `.github/workflows/` names an `.apk`, publishes a release (`gh release create`/`upload`, `action-gh-release`) and
  its `on: push` filter (`branches`, `branches-ignore`, `paths`, `paths-ignore`; a trigger with only `tags` / `tags-ignore`
  does not take a branch push, as on GitHub: signal-bot's `app-release.yml`, 0aa74ed) takes the shipped commit's files,
  Ship adds a step after the deploy: the unit `todoimpl-apk-<card>` (outside the gate lock: it mostly waits on GitHub) waits for that
  workflow's run of the commit (15 min to show up, 1 h to finish), takes the release whose target is the commit,
  downloads its `.apk` and, holding the app's package lease (`python_pkg.phone_lease`, as phone_deploy does), checks
  its signer with apksigner (the installed app's, or kuhy's release key for a first install), runs `adb install -r`
  and reads the version back (`dumpsys package`) against `<app>-<x.y.z>-build.<code>.apk` (`runner/apkguard.py`).
  A Pixel already on that build or newer is left alone. A green run that skipped jobs (its own change filter, e.g. signal-bot `ci.yml`'s job-level `if`) and published no
  release owes the Pixel nothing: the step passes without an install. Meanwhile the card reads
  "shipping: waiting for CI run <link> (in_progress)", then "downloading ...", "installing ..."; its parts read built.
  The note closes and the run is `shipped` only after the check. The Pixel not in adb (exit 30) rests the card as
  "wait for phone to connect, then update the app" (`appfix.phone_wait`), and the phone watcher ships it again when
  the Pixel attaches; the lease held by another session, or a CI run still going after 1 h, reruns later (exit 52,
  the Ship ladder: about 4 h of waits, then Needs you). A red CI run, no release, a failed
  install or the wrong version goes to the session's fix turn first, briefed with the failed steps' log (`gh run
  view --log-failed`), like a red deploy (2 per Start); then Needs you. A signer mismatch (never worked around,
  never an uninstall) or no apksigner go to Needs you at once, except the Pixel's app on this PC's debug key
  under a CI build on kuhy's release key: `runner/apkrotate.py` re-signs it with the debug -> release lineage
  (`~/.android/release/debug-to-release.lineage`, APK Signature Scheme v3) and `install -r` keeps the data while
  the app takes the release key (kuhy 2026-12-07: "resilient to losing data when the app gets uninstalled"). A protected app (the workout app) installs too,
  `install -r` only (kuhy 2026-12-07: "make todo implementer be able to install it itself"). The app's gradle
  file may sit 3 folders deep.
- **Checks red after the rebase (T2008).** Ship's re-run of the checks on the rebased tree used to end in Needs you.
  Now the session gets a fix turn (red tails, "fix them yourself: commit, rebase, push, deploy"), same bounce and counter
  (`ship_fixes`, 2) as a refused commit; the third time is Needs you. `ask_grants` could not bound it: a finished turn
  clears it.
- **A red check gets one more run (`T2679`).** Ship runs each red check once more on the same tree.
  If that run is green, Ship sends the work out with no fix turn.
  Builds that load the box can make a test time out. One more run saves a fix turn.
- **Deploy red after the push (T2050).** `DeployFailedError` (exit N or timeout) no longer waits for a Retry click: the
  session gets a fix turn with the deploy output and "fix it yourself: bump and tag the changed package, push,
  redeploy, read the result" (a deploy check like "X changed after <tag>: bump and release" is its job, `DEPLOY` in
  `prompts/standing.py`). The implement drive drops `pushed.json`, so its commits and tag ship as pushed work and the
  deploy runs again. 2 fix turns per Start (`deploy_fixes`, `shipfix.MAX_DEPLOY_FIXES`; Start, Retry and a note clear
  it), then Needs you; its text leads with the deploy's own `FAIL` lines when the 600-char tail would cut them. A
  phone wait (`appfix.phone_wait`) comes first; a blocked pull (T2007) gets no fix turn. Umbrella children get it
  too (T2343). A failure that is not the phone's (exit 30) drops the phone wait an earlier deploy left (T2465).
- **Umbrella card.** Before it says Needs you, settle revives every child the board retries itself (T2511).
  Children that are pushed but not deployed are listed apart from children that need kuhy:
  `3 of 7 children need you: a (why); b. 4 pushed, not deployed: c (declares no deploy: command in CLAUDE.md); ...`.
- **Self-healing.** The implement prompt (`prompts/standing.py`, `DEPLOY`) tells a session to add the line when the repo
  lacks one, and a Ship that finds none sends the session back to add it (below).

## Ship failures Claude can fix (kuhy, 2026-11-19; `runner/shipfix.py`, `umbrella/revive.py`, T2340-T2344)

Umbrella 2556952d-0 sat in Needs you with 24 children whose failures were all Claude's work. Only a physical tap,
a secret only kuhy has or a decision with no recommended answer may stay in Needs you. `shipfix.heal` routes the
rest. A plain rerun rests the run in `paused_retry` (kind `killed`) on the retry ladder and resumes at `shipping`.
A fix turn goes to `implement` with a brief and `reship`, and the push record is dropped first, so edits the
session leaves are squashed and pushed. Start and Retry clear every counter (also a child's, `umbrella/run.py`).

| Failure (`NeedsYouError` subclass) | First | Then | Bound, then Needs you |
| --- | --- | --- | --- |
| Gate step killed while its log holds only the build lock's wait line (`GateRedError.waited_only`) | rerun, not counted as a kill | rerun | `gate_waits` 12 |
| Gate step killed by a signal (exit < 0, 137, 143), e.g. OOM at capped.sh's 4 GiB | one rerun (`gate_kills`) | fix turn: shard it finer or cut its memory | `ship_fixes` 2 |
| Gate step red (`GateRedError`) | fix turn with its tail | fix turn | `ship_fixes` 2 |
| No `- deploy:` line (`NoDeployLineError`) | fix turn: add a working line and run it, or `- deploy: none (<why>)` | fix turn | `deploy_fixes` 2; the text then says Retry gives 2 more |
| Deploy busy: exit 52, "rerun later" (tunedeck while it plays music, T2409); exit 40 "is held by another session", the phone lease (T2688); "warm gradle daemon failed to start", phone_deploy's exit 34 under any exit (T2687) | rerun on the ladder, no fix turn | rerun | `retries` 12 (about 4 h) |
| Deploy red (`DeployFailedError`), umbrella child or not | phone wait if the phone is why; a kill (exit < 0) reruns once (`deploy_kills`) | fix turn with the deploy log tail | `deploy_fixes` 2 |

The -15 exits of 2556952d's gate steps (habit_stack, screen-locker, home_inventory) were OOM kills of the step's
capped scope after it had the build lock, not a timeout of the wait: the queue is outside every step's timer
(`buildlock.held`), and the wait line is only the first log line.

**Children that already failed (T2344).** `recovery.interrupted` (server start) looks into every failed umbrella:
`revive.children` rebuilds each failed child's failure from its error text (a deploy's tail from
`<child>/deploy/exit.json`) and asks `shipfix.heal`. A rerun puts the child in `shipping` at once (its
`ship_resumes` start afresh), a fix turn in `implement`; the count is saved before any drive, so restarts never
revive a child without end. When any child revived, the umbrella goes back to `implement` and is queued.
`revive.ship_again` (a cut Ship, a dirty step whose files are clean, a deploy that only refused a dirty checkout,
the dirty text before T2507) also revives failed top-level cards into `shipping` at server start (T2517). Each card
or child revives at most once per text (`ship_revives`; T2511's `refusal_revives` counts), so none loops, and
only while the board shows the card (an umbrella: itself) in Needs you: a note done or won't do, or a todo app
that does not answer, revives nothing.
