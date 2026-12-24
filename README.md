# This app does the tasks from the todo app

`todoImplementer` shows a board of the notes from kuhy's todo app.
You load the board and see each note that still waits.
The board groups the notes by repo.
You can start up to three notes at once.
Each note gets its own git `worktree`.
Each note takes six steps: `Spec`, `Plan`, `Implement`, `Checks`, `Review` loop, `Verify`.
When the checks pass, the app ships the work with no help.
It does a push and a deploy, shuts the note, and drops the `worktree`.
The board shows a live feed of what each task does.
Each task has a box that sends text to `Claude`.
Each task has a `resume` command that you can copy.
You can use the board on a phone.

## The app keeps its state in these spots

- The todo app keeps the tasks in its `MCP` store.
- `~/.cache/todoImplementer/<id8>/` holds the state of each run.
- `DOCS-spec.md` holds the full spec with all the facts.

## These steps run the app

```sh
uv sync --frozen
uv run --frozen python -m todoimpl.http.main      # it serves the board at http://127.0.0.1:8786
make fast                                         # it runs all the gates (a commit runs 10 s of them, CI all tests)
```

The app needs `claude` on your `PATH`.
It needs the todo app's `MCP` on `127.0.0.1:8735`.
The `deploy/` folder holds the files for the live deploy.
They set up a `systemd` user `unit`, `Caddy`, and a `Google` sign-in.
