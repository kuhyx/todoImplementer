# One card per repo: kuhy's own task from the board (`POST /api/new-task`)

Split out of `DOCS-repotask.md` (the card, parts, cycles and ticks, the per-repo lock, defaults, a note after the ship).

## kuhy's own task from the board: `POST /api/new-task`

The `+` on the board shows a form.

- First he picks where the task goes: none, all, or some repos.
- He can type an `owner/name` that the board does not list.
- The picks then fold to one row, and a click shows them again.
- Then he writes the task in one box.
- The first line names the task (`splitNote`).
- The text keeps a first line of more than 200 signs.
- The form sends one task, and it names all the repos he picked.
- With none or all, the task has no repo.
- `DOCS-triage.md` tells what the board then does.
- He can pick, drop or paste files of each kind.
- A file can have `100 MB`, and a task can have `500 MB`.
- The app and the server both check the size.
- The page sends each file once to `POST /api/upload` (`http/upload.py`, `newtask/uploads.py`).
- The server keeps the file in `$TODOIMPL_HOME/uploads/<id>/` for 24 hours.
- The page then sends the task (`new_task` in `contracts/requests.schema.json`).
- The phone sends its shots in that same call (`images`), up to `40 MB`.
- `http/newtask.py`, `newtask/service.py` and `newtask/images.py` hold the code.

1. The title is the first line of real text, `[Image #N]` refs taken out (T2481, `newtask/titles.py`, the same
   rule in the page and the app); the body then keeps the whole text so every ref keeps its link. A note with no
   text keeps `[Image #1]`. Two parts may share a title (T2482): a handoff rerun finds its own part by its key.
2. The files go to a fresh uuid4 folder: relay pictures as `<n>.jpg`, uploads hard-linked (else copied) byte-identical to
   `<uuid4>.<ext>` (ext lower-cased, `bin` when unusable, the todo app's own rule) (root `$TODOIMPL_IMAGES_ROOT`, default
   `~/data/cloud/todo-images`, which dufs serves as `https://kuhy-cloud.duckdns.org/todo-images/`), written atomically.
3. `add_task` appends `## title` with the details and one link per file, `![](<dufs url>)` for an image and
   `[name](<dufs url>)` for anything else (the todo app's format), to the repo's open note
   (or creates one). The cache is refreshed at once, so the card is there before the answer.
4. The board then starts the card.
   - A click on Start runs the same code (`_action`).
   - It starts a new card and a card that waits.
   - A card with a session gets the part in that session (`DOCS-term.md`, "New parts").
   - The page gets `{ok, note, started, task}` and shows the card.
   - `started` says that Claude has the task.
   - `MANUAL WORK REQUIRED:` marks a part for kuhy.
   - The board does not start the card for such a part.

Sessions cannot log in to dufs, so every stage prompt rewrites those links to the local paths and adds one line
asking the session to open each with Read (`prompts/texts.py`, `newtask/images.localize`); this covers files
attached in the todo app too. Each file found on this PC is first copied to `<run dir>/attachments/<folder>/<file>`
and the line names the copy (`images.copy_into`). Every turn gets the images root as an extra `--add-dir` when it exists.

### One task can name more than one repo

kuhy sent this task on 2027-01-01 (`90e6bbdc-0`).
He picked some repos and got one task for each.
He wants one task that knows all of them.

- The app sends the list in `repos`.
- The note has no `repo` of its own.
- Its first line lists them: `Repos: kuhyx/a, kuhyx/b` (`manyrepo.py`).
- The server turns his `## ` lines to `### `.
- So the note makes one card.
- The server drops a repo that GitHub does not have.
- The app then names the repos that the server dropped.
- Claude owns the card, and a click on Start runs it at once.
- The card lists its `repos`, and the board finds it by each of them.
- The board starts one session in the run folder.
- Each repo gets its own worktree there: `<run dir>/wt-<name>` (`runner/manytrees.py`).
- Each worktree has the branch `todo/<card>`.
- The board tells the session where each worktree is.
- The session must check each repo and land each one.
- At the end the session tells what it did in each.
- If a repo has no worktree, the session gets the cause.
- If no repo has a worktree, the card shows the cause.
- A new prompt to a done card brings the worktrees back (`runner/reopen.py`).

The board lists only live repos:

- GitHub gives the board a list of live repos.
- The board drops each repo of his that is not on that list.
- The board keeps each repo that is not his.
- A file (`<run root>/known-repos.json`) keeps the list.
- The board says no to a task for a dead repo (`bad_request`).
- Done cards on a repo that GitHub lost make it dead too.
- The app then sends the task to the other repos.
- `board/offered.py` holds the code.

A repo-less New task that repeats an open note (the same title, one body the start of the other, no files) adds
nothing and answers with that note (`newtask/service.twin`). kuhy's note from the todo app came in again from the
board 8 minutes later (c3b64c37 and f8c35a27, 2026-12-15): two cards, and his Opus pick sat on the one not running.
