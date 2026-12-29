# One card per repo: kuhy's own task from the board (`POST /api/new-task`)

Split out of `DOCS-repotask.md` (the card, parts, cycles and ticks, the per-repo lock, defaults, a note after the ship).

## kuhy's own task from the board: `POST /api/new-task`

The toolbar's + opens a dialog. Step one is where the task goes (`new-task-chooser.ts`): chips for none, all and each
board repo, several at once; a typed `owner/name` filters the chips and Enter adds one not on the board. Once picked
it folds to one row of the picks; a click opens it again. Step two is one description box (18 rows) whose first line
is the title (`splitNote`; a first line over 200 characters keeps the whole text as the body). Then one row: attach,
camera, the attachments, close and OK. OK sends one task per picked repo; none and all send one repo-less note that
triage routes (`DOCS-triage.md`). A sent repo leaves the picks, so a retry after a refusal sends nothing twice. Each
file uploads once: the server hard-links (else copies) it into each task and the 24 h sweep drops it (T2399). Files: any (picker with no
type filter, multi-select; a camera picker on touch devices; Ctrl+V; drag and drop). Images show as thumbnails, other files as a file icon and their name; each has a remove button. Caps: 100 MB
per file, 500 MB per task, refused by name before upload (and again by the server). On Create the page sends each
file unchanged to `POST /api/upload` (raw body, name percent-encoded in `X-Todoimpl-Name`; Origin and token checked
before a byte is read; streamed to `$TODOIMPL_HOME/uploads/<id>/`, swept after 24 h; `http/upload.py`,
`newtask/uploads.py`), then posts `{repo?, title, body, files: [id]}` (`contracts/requests.schema.json` `new_task`).
The relay's JSON `images: [{data_b64}]` (JPEG, 8 x 6 MB, 40 MB per request) still works. At 640 px or less the dialog
fills the visible viewport (`visualViewport`), the description grows with its text and the button row stays pinned.
Code: `http/newtask.py`, `newtask/service.py`, `newtask/images.py`.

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
