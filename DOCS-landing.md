# Sessions land their own work (kuhy, 2026-11-09)

Board sessions kept parking cards on asks that were only permission ("OK me to commit and push", "press Retry",
"send a `LONG:` turn", "editing main is off-limits"). The decision: a session lands its own work and asks kuhy only
for what he alone can give.

## The grant (`server/todoimpl/prompts/standing.py`, T2053)

Work-stage prompts no longer carry it (kuhy, 2026-11-28, `DOCS-turns-lean.md`, "A lean first call"); the text
stays in `standing.py`. What it said:

- Commit freely in the worktree. To land: `git fetch`, rebase onto `origin/<base>`, run the repo's gate,
  `git push origin HEAD:<base>`, push any tags. `<base>` is the repo's default branch (`extra["base_branch"]`).
- Never edit or commit in kuhy's own checkout (`~/src/<repo>`) working tree. Work in another repo goes in a worktree
  the session creates under its run dir (`git -C ~/src/<other> worktree add <run dir>/wt-<name> -b todo/<item id>
  origin/main`), landed the same way. `~/src/todo` is edited the same way.
- The limit is enforced (T2464, T2515, T2519): writer tools are denied under `~/src` for every turn, a free worker's
  shell sees `~/src` read-only, and what any turn still leaves in any checkout there is logged for its card.
  Details: `DOCS-tiers.md`, "kuhy's checkouts stay his". The grant also forbids stash, checkout, apply and reset
  there; a dirty checkout is the board's.
- Also granted: installers, confirm scripts and other repo scripts, marker files, approving its own drafts.
- Heavy commands still go through `capped.sh`. Every tool call is one step that ends within 60 s (one gate step or
  test shard, push and deploy as calls of their own), because the stall watch files any quiet stretch over 60 s
  as a top-priority bug (T2411). Only a job that cannot be split (a release build) runs via
  `systemd-run --user --collect` while the session waits.
- kuhy is asked only for a `Q:` question round, a decision, a check only he can hear (audio) and physical taps.
  Phone, device, emulator and E2E checks are the session's own (T2048).

Sessions need the session policy (`~/.config/todoImplementer/session-policy.json`) to push: without one the built-in
`git push` deny still applies (DOCS-spec-selfheal.md, "Permission blocks heal themselves").

## Where a repo lives (kuhy, 2026-11-19; `board/repos.py`, `board/clone.py`, T2079)

The board used to assume `~/src/<name>`; claude-config lives in `~/.claude`, so its Start said "repo not found".
`repo_path` is the one resolver (board check, runner `repo_dir`, ship, deploy, triage), in this order:

1. The override file `~/.config/todoImplementer/repo-paths.json` (`$TODOIMPL_REPO_PATHS`): `{"owner/name": "/abs/path"}`.
2. `~/src/<name>` (`$TODOIMPL_SRC`), unless its origin is some other repo.
3. A map from origin remote (`github.com/<owner>/<name>`, https or ssh, case-blind) to checkout, built by one-level
   scans of `~/src/*`, `~/src/testsAndMisc/*`, `~/praca_magisterska` and its children, and `~/.claude`
   (`$TODOIMPL_REPO_ROOTS`, an `os.pathsep` list, replaces all but `~/src`). Kept 10 min; rebuilt on any miss and when
   a hit's checkout is gone. Never a recursive walk of `~`.
4. Nothing found: `~/src/<name>`, the path Start clones into.

A relative repo is never "missing" on the board. The first attach of a run (`repo_dir(clone=True)`) with no checkout
runs `gh repo clone owner/name ~/src/<name>` (15 min cap), as the new-repo flow does; a failed clone ends the run in
Needs you (`run_failed`, Retry works) with gh's error. Absolute-path repos still show "repo <path> not found".
A new project (T2377): when gh says the repo does not exist ("Could not resolve to a Repository") and its owner is
`kuhyx`, Start runs `gh repo create kuhyx/<name> --private|--public --add-readme` (a README commit on the default
branch, so worktrees branch off it), clones it, and the run goes on; the session writes the scaffold. A note line
`visibility: public` (or `private`, outside code fences, case-blind) picks the visibility; no line, or both, means
private. Any other clone failure (network, auth) and any other owner fail as before and create nothing. The
standing grant tells sessions to write that line on every new-project note they file.

Start does not bring back a repo that kuhy put in `kuhyx/archive` (kuhy, 2026-12-07).
Start first asks GitHub for a `<name>/` folder in `kuhyx/archive` and `kuhyx/archive-private`.
If one has it, Start puts the run in Needs you (`handed_to_you`).
Then kuhy points the note at a live repo, or shuts it.
A 404 from both means no such folder, so Start makes the repo.
Each other fail of that check makes no repo (`run_failed`).
Old notes had brought back 17 gone repos as blank ones.
A repo kuhy merged into another repo has no archive folder.
List it in `~/.config/todoImplementer/retired-repos`: one `<name> <where it went>` per line.
Start does not make a listed repo either (`board/retired.py`).
The errors loop and umbrella drives count each retired repo as archived.
So no new ticket names it, and an open child of it is dropped.

Sessions work in their own worktree off the resolved checkout; Ship and deploy run there too, so claude-config
deploys with a pull in `~/.claude` (`- deploy:` line of its CLAUDE.md: a ff-only pull there).

One name per real repo (T2272): `repos.canonical` names a repo by the hosted origin of the checkout it runs in
(the URL's own case). feedback_inbox filed `kuhyx/codename-game`, a repo that does not exist, for ~/src/codename-game,
whose origin is `Sepci0/codename-game`; the board listed both and gave each a card. Now the board fetch rewrites an
open note filed under another spelling (owner, name or case) through `update_task` (so `list_tasks(repo=)` finds it), shows closed notes
and shipped runs under the origin (one Done card per repo: the real name's own run dir, else the newest), and the
New task form files a typed alias under the origin. A repo with no checkout, or a checkout with no hosted origin
(a local bare path, no remote), keeps its name. Answers are kept 10 min.

## Rebase on every drive (`runner/worktree.py`, T1864)

`attach` runs at the start of each drive: fetch, then `git rebase --autostash origin/<base>` in a reused worktree,
and `base_sha` is recomputed. Work the session already pushed (HEAD on origin, past the old base) is left alone and
keeps its old base, so the drawer diff still shows it. A conflict is left as git left it (never aborted):
`extra["rebase_conflict"]` makes every prompt carry "the worktree was rebased onto <ref> and has conflicts: resolve
them first" until HEAD contains the ref again. No rebase in the Ship drive or while an adopted turn is still editing
(T1866); Ship refuses a tree with unresolved conflicts instead of committing the markers.

## Since Step 3 (2026-12-14): the session lands it

Every card is a Claude Code terminal session (`DOCS-term.md`). It commits, pushes and deploys as the repo's CLAUDE.md
says, as kuhy's own sessions do; the board no longer ships. Gone with the old pipeline: the grant backstop
(`runner/grant.py`), self-resume, the gate before Ship, Ship itself, its deploy and APK steps and the Ship fix turns.

What stays is the deploy line (`runner/deployline.py`, read by the no-limit runner and the restart rules): a bullet
``- deploy: `<command>` `` in the Commands section of a repo's CLAUDE.md, read at HEAD outside code fences. A repo where
nothing runs or installs anywhere says ``- deploy: none (<why>)``; a `none` with no reason is no declaration.

## A resting run frees its disk (`runner/reap.py`, T2433)

Ship removed only `<run>/wt`; the `<run>/wt-<name>` worktrees sessions add for other repos and their venvs stayed
(the run root reached 112 GB). When a run comes to rest at `shipped`, `cancelled` or `done_manually`
(drive end, an idle Cancel or Done manually), a thread removes every clean `<run>/wt*` worktree through the
repo that owns it (`git worktree remove --force`, `prune`), deletes its `todo/*` branch when every commit is on a
remote or landed by content (`git cherry`), keeps it otherwise (Retry and Restart re-add the worktree from it), and
deletes top-level venvs and `node_modules`. It never touches a worktree with uncommitted changes, a run with a live
turn, a pending inbox, handoff or Done-manually file, a dir some process has as cwd, or a run a Start took back
(asked again before each worktree). First it stops every active user service whose WorkingDirectory is in a
`<run>/wt*` dir (`runner/units.py`, T2494: a session's dev server outlived its worktree). state.json, events, logs,
shots and turn files stay: the board reads them.

A session can end and leave a program on.
You close the card.
Then `runner/leftbehind.py` stops such a program.
Each minute it checks each test browser with no window.
It stops one that lost its `flutter test`.

- It stops a browser with no window.
- It stops a `godot` with no window.
- It stops each `Xvfb`.
- It stops each `flutter_tester`.
- It keeps a program if its session still runs.
- It keeps each program that you can see.
- It keeps each program that other cards share.

One day later, `runner/scratch.py` cleans the rest of the run.

- It drops each copy of a repo that holds no work of its own.
- It drops what a build made.
- It drops each big folder that a session made.
- It drops each `apk` and each raw screen file (`.raw`).
- It keeps the files that you sent.
- It drops what a stopped child of a closed card made.
- It keeps a copy that holds work we did not push.
- It keeps the folders in `KEEP`, such as `shots` and `logs`.

The night run does this for each run.

Older runs: `python -m todoimpl.runner.sweep [--apply] [--exclude <run id>] [--budget 20]` (dry run by default,
failed runs included; the budget is checked before each worktree, exit 3 = spent, run it again). A Done
manually click that a restart settled (`stopping.recover`) waits for the next sweep.
