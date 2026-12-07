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

## Backstop (`runner/grant.py`, T1863)

A turn that ends on `A:` whose concrete ask (`board/ask.py`) is permission (OK me, approve, permission, may I, whether
to commit|push|merge, press Retry, send a `LONG:`, write ... by hand, run ... yourself, after the server commits,
off-limits ...) or any ask for something Claude can run itself (a command, a deploy such as `deploy-todoimpl`, a restart,
sudo, a push, a write under ~ outside ~/src/<repo>; T2006) resumes the same session with a fixed `(runner) Granted: do it yourself ... run it,
then rerun the card's checks` note and a feed line `auto-granted, the session resumes: <ask>`. Never granted: asks only
kuhy can answer (phone, Pixel, plug, tap, screen, screenshot, audio, a password, login, token or secret, a decision such
as "which ..." or "do you want ...") and a reply with an `ask` block holding a `choice` or `screenshot`. Bounds: once per
stage (`extra["ask_grants"]`, cleared when a turn ends on anything but `A:`) and twice per run (`extra["ask_grant_total"]`,
cleared by Start, Retry and a note from kuhy). The count is saved before the granted turn starts, so a restart cannot
grant the same ask twice. A further ask parks the card as before. Not used in the spec and plan stages, nor while a
phone wait is set. No LLM. The standing grant tells sessions the same: never end on `A:` for what you can run.

### Self-resume (`runner/resume.py`, T2104)

An `A:` whose resume text is only commands and waits (`Resume by ...`, `is-active`, `when it finishes`) with nothing of kuhy's in it (no plug, audio, Ship click, credential, decision, ask block; a phone/screen check is Claude's own) does not park: the run rests in `paused_retry` on the retry ladder (1, 2, 5, 10 min, then 30 min) and the stage reruns with the ask as `(runner) Resume it yourself` prompt. 12 passes per run (`extra["self_resumes"]`, cleared by Start, Retry and a note), then the card parks as before. A phone wait the Pixel was already in (`tried_attached`) stays set and is no cable ask; an untried one is kuhy's cable and is left alone. Runs before the grant backstop and, unlike it, does not skip a phone wait.

## Where a repo lives (kuhy, 2026-11-19; `board/repos.py`, `board/clone.py`, T2079)

The board used to assume `~/src/<name>`; claude-config lives in `~/.claude`, so its Start said "repo not found".
`repo_path` is the one resolver (board check, runner `repo_dir`, ship, deploy, closing, triage), in this order:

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

Sessions work in their own worktree off the resolved checkout; Ship, closing and deploy run there too, so claude-config
deploys with a pull in `~/.claude` (`- deploy:` line of its CLAUDE.md: a ff-only pull there).

One name per real repo (T2272): `repos.canonical` names a repo by the hosted origin of the checkout it runs in
(the URL's own case). feedback_inbox filed `kuhyx/cleanup-plate`, a repo that does not exist, for ~/src/cleanup-plate,
whose origin is `Sepci0/cleanup-plate`; the board listed both and gave each a card. Now the board fetch rewrites an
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

## Ship by itself (kuhy, 2026-11-19; `runner/hold.py`, T2060)

kuhy: "Ready to ship category and column is stupid if it is ready to ship just ship automatically". A card whose
plan, live check and checks are green goes from `checks` straight to `shipping` (squash, rebase, gate, push ff-only,
deploy per the repo's `deploy:` line, close), and a closing run closes its note as soon as its own re-run is green.
No click, no `Ready to ship` / `Ready to close` status or column; `shipping` shows in Running.

- **Loader.** The card's line reads `shipping: <step>` (squashing the work, rebasing, running the checks, pushing,
  deploying, closing the note) from `run.extra.ship_step`, set by `ShipPlan.step`; the web card draws a spinner
  before it. Each step also lands in the activity feed.
- **Restart.** A run found at `gate` when the server starts (an older server left it) is queued in `shipping`, a
  closing one in `closing` with `close_only` (no second Sonnet turn): `runner/recovery.py`.
- **Failure.** Any Ship or deploy failure takes the paths in `DOCS-landing-deploy.md` and `DOCS-errors.md` (Needs you with Retry,
  the session fix turns, "pushed, not deployed"). Retry of a failed Ship goes to `shipping`, never to a rest.
- **No buttons.** The board offers no Ship, Close or Auto-ship tick; the `ship` and `close` routes and relay kinds
  stay and answer `disabled`. A stuck card is a failed one: Retry.
- **FCM.** The "ready" ping is gone (`DOCS-native-app-relay-fcm.md`).
- **Test seam.** `TODOIMPL_HOLD_GATE=1` brings the old rest at `gate` back. Only the test suite sets it
  (`tests/conftest.py`), to drive Ship by hand; `tests/runner/test_runner_ship_all.py` runs the real rule.

## The board runs the gate before Ship (kuhy, 2026-11-28; `runner/shipgate.py`)

Sessions never run the suite. In `checks`, after the other checks, the board runs the worktree's CLAUDE.md `gate:`
(else `test:`) bullet as a `run_job` unit named `gate` under `capped.sh` (no bullet: `checks.discover` only; with
one, the auto `make test` is dropped). Red resumes the session once (`job <id> (<cmd>) exited <n>` + last 40 lines
as the `fix` tail; its `D:` returns to `checks`); a second red is Needs you. State: `extra.gate_job`.

## Ship (`runner/ship.py`, T1865)

A branch the session committed ships as before (squash, rebase, gate, push). A branch with a clean tree whose HEAD is
on origin gets no new commit and no push: it closes with "Pushed by the session: <short shas>." and cleans up, and
`state.ship` has no `pushed_at`. Its checks run again first (T1964), because the session never ran them for this
HEAD: red checks end in Needs you and nothing is deployed. The worktree first fast-forwards to origin, so the
checks see origin's tree, not a push days old whose reds origin already fixed (T2672). Partly pushed work squashes only what origin lacks (the
merge base is the last pushed commit). Every path that pushed then deploys (`DOCS-landing-deploy.md`) before it closes the note.
A round that changed no code (clean tree, HEAD on origin, nothing past `base_sha`) closes the same way with
"Closed with no code change." after its checks, Ship click or auto-ship (T2361); only local commits whose net diff is
empty and that origin lacks still end in "Nothing to ship". The squash leaves out a root `plan.md` or `live_check.md`
(the stage files belong in the run dir) as the merge base had them, unless the item names them (T2674).

Done means deployed (the `- deploy:` line, the deploy unit, retry, restart mid-Ship, deploy into kuhy's checkout) and
Ship failures Claude can fix (T2340-T2344): `DOCS-landing-deploy.md`.

## A resting run frees its disk (`runner/reap.py`, T2433)

Ship removed only `<run>/wt`; the `<run>/wt-<name>` worktrees sessions add for other repos and their venvs stayed
(the run root reached 112 GB). When a run comes to rest at `shipped`, `closed`, `cancelled` or `done_manually`
(drive end, Close, an idle Cancel or Done manually), a thread removes every clean `<run>/wt*` worktree through the
repo that owns it (`git worktree remove --force`, `prune`), deletes its `todo/*` branch when every commit is on a
remote or landed by content (`git cherry`), keeps it otherwise (Retry and Restart re-add the worktree from it), and
deletes top-level venvs and `node_modules`. It never touches a worktree with uncommitted changes, a run with a live
turn, a pending inbox, handoff or Done-manually file, a dir some process has as cwd, or a run a Start took back
(asked again before each worktree). First it stops every active user service whose WorkingDirectory is in a
`<run>/wt*` dir (`runner/units.py`, T2494: a session's dev server outlived its worktree). state.json, events, logs,
shots and turn files stay: the board reads them.
Older runs: `python -m todoimpl.runner.sweep [--apply] [--exclude <run id>] [--budget 20]` (dry run by default,
failed runs included; the budget is checked before each worktree, exit 3 = spent, run it again). A Done
manually click that a restart settled (`stopping.recover`) waits for the next sweep.
