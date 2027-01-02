# Cards as terminal sessions

A card can run as a real Claude Code session in tmux.
It then works the way kuhy's own `claude` works in a shell.
The file `<run root>/term.on` turns this on for new drives.
An empty file turns it on for each card. A file of card ids turns it on for those cards.
With no such file, the board runs the old stage steps.
Since 2026-12-14 the live root has an empty `term.on`: every card runs this way (plan Step 3).

## The host

- One tmux server runs on its own socket: `tmux -L todoimpl`.
- The user unit `todoimpl-tmux.service` runs it, in `todoimpl.slice`.
  - It reads its setup from `deploy/todoimpl-tmux.conf`.
  - Its `copy-command` copies the text he marks with the mouse.
  - `scripts/deploy.sh` puts the unit in place and starts it.
  - The deploy never starts it again: that would end each session.
  - The server lives on through a new board, a deploy and the night lock.
  - `scripts/term_lockdown_drill.py` checks this: a GUI client goes, and its session runs on.
  - It has no `DISPLAY`, so no session needs a screen.
- Each card has one session, `ti-<card>`.
  - The session runs his own `claude` script through `zsh -ic`.
  - So his hooks, his model and the 150k handoff all run, as in his shell.
  - The first prompt is the note: its name, its text and its files.
  - The board keeps that prompt in `<run>/term-prompt.md`.
  - The session works in the card's worktree.
  - If a task names more repos, its session has a worktree of each (`DOCS-repotask-newtask.md`).
  - A note with no repo works in its run folder.
  - A model pin adds `--model`. With no pin, his own model runs.
  - The session gets the env of a board turn (`host.card_env`, `buildlock.turn_env`).
    - So its builds wait for one of the three build slots, and its side jobs run in the card's capped slice.
    - Without it, a dozen open cards built at once and swapped the PC to a crawl (2026-12-23).
    - A session opened before that has the old env in its shell, so each 150k handoff starts in it again.
      There the `SessionStart` hook (`ti_status.backfill`) sources `<run>/term-env.sh`, written once for the open cards.
  - Before the start the board trusts the folder for Claude Code (`term/trust.py`).
    - Claude Code asks "trust this folder?" the first time it opens a repo, and its first choice is "No, exit".
    - Nobody answers it in the pane: 7d988c9f-0 (a repo triage had just made) sat there 5 h as Working.
    - So `~/.claude.json` gets `projects[<path>].hasTrustDialogAccepted`, for the repo root and the folder.
- `term/driver.py` starts the session. The card then rests at stage `term`.
- If tmux says no, the card fails and shows why. Retry starts it again.

## After a reboot

- Each card's session and his own come back: `DOCS-term-reboot.md`.

## Cards spend the free credits

- A card's pane runs the SDK REPL while the credits have room: `DOCS-term-credits.md`.

## Cutover

A card the old stage steps ran has its own Claude session (`session_id` in its state).
`term/cutover.py` moves it into `ti-<card>` with `claude --resume <id>`, in the same worktree, so the
same transcript goes on:

- the prompt starts with a notice: the board no longer ships, pushes or runs rounds for it, so rules of the old
  board prompts ("never push", "the server ships") are gone, and the repo's CLAUDE.md decides push and deploy;
  without it the first card resumed (7ea3770e-0) committed and stopped short of a push;
- then his notes sent since, if there are any;
- else, when its last reply waits on him (`Q:` or `A:`), it is asked to say again what it needs;
- else "continue".

- A headless turn that still runs ends first, an umbrella child's too: resuming a live session would fork it,
  and two sessions in one worktree undo each other's edits (seen live on 7ea3770e-0 at the cutover).
  The card stays Working meanwhile; Cancel stops that turn.
- The board queues each card that waits on him at each start.
  "Waits on him" means Needs you, plan limit or phone (`runner/recovery.py`, `moves_now`).
  The next drive moves a card that works or waits in line.
- Step 3 drops the old start rules (`recovery.py`).
  The board does not ship a cut Ship twice. A gate run does not close the card.
  The board does not wake failed runs or their child cards.
  The board sends his note to the session at once.
  Step 3 drops the `latenote` code.
  The board does not ship the app when he plugs the phone in.
  The session does all this on its own, as his own sessions do.
- A new cycle (Start after Cancel) forgets the old session: it starts fresh from the note.

## What the board does to a session

- `term/keys.py` pastes the text and then sends the `Enter` key.
- tmux drops each key while he looks at old lines in the window.
- So the board ends that view before each key.
- The board says "Sent" once Claude takes the text.
- Claude Code queues the text while a turn runs.
- Send on a dead session runs `claude --resume <id> <text>` in the same tmux session. A capped one, or one still handing off: DOCS-term-reboot.md.
- A model pick types `/model <id>` in the session.
- A session that has not reached its first hook (no `term.json`) is started again on the new pin instead.
  `/model` and Enter would land in whatever dialog holds it.
- The drawer of a running card has the model and priority pickers beside Send.
- If Claude Code asks "Switch model?", the pick says yes with Enter.
- `/model` also saves the pick in `~/.claude/settings.json` as the default for each new session.
- So the pick then puts his old default back.
- The card keeps its new model.
- A Haiku pick once set Haiku for his new sessions (2026-12-14).
- Cancel and Done both kill the tmux session.
- Send wakes a Done card's session (`DOCS-manual.md`).
- "Open in terminal" opens a Terminator window on the session, never as a child of the board.
- With no X display (the night lock), that button is grey: "night lockdown: no display".
- The `Open` button shows the last file that the session sent or named.
  - A small button next to it shows the folder of that file.
  - `term/madefiles.py` finds the file in the transcript. The watch saves its path on the card.
  - The server shows the path that it saved. A request never names a path.
  - `VIEWED` lists the kinds of file that count.
    It holds no script, for `xdg-open` could run one.
  - The server skips a file from the card's own source tree.
  - Only the PC page has these buttons.
- The "Copy attach command" button gives `tmux -L todoimpl attach -t '=ti-<card>'`.
- `C-b d` leaves the session, which goes on.

## New parts

- A repo card's first prompt holds the parts it had then.
- A part can land on the card later: the board's +, a moved session or a ticket.
- The board gives the session each new part at once.
  - `runner/partsend.py` has the code (`send_now`).
  - He types a new ask the same way (`term/parts.py`).
  - He may have quit the session. The board then starts it again with the part.
  - A session can not take a part while it asks him for a yes.
  - It can not take one on top of his own draft.
  - The board then keeps the part. `repotask/autosend.py` sends it later.
  - `started` says that the session has the part.
  - The board once pressed Start for this (kuhy, 2026-12-29).
  - But a card with a session has no Start.
  - `run.extra["term_parts"]` keeps the keys the session was given.
- `repotask/autosend.py` sends a part he writes in the todo app (kuhy, 2026-12-23).
  - It waits until the part has read the same for 5 minutes, as he may still be typing.
  - `new-parts.json` keeps that time when the board starts again (`repotask/quiet.py`).
  - The session must be at work, finished, or waiting for his answer. One that has quit waits for Start.
  - Its input box must be empty (`term/inputbox.py`). So no draft of his goes out, and no dialog is answered.
  - An error ticket is not sent so. Its own loop has a usage gate (`DOCS-errors.md`); Start still sends it.
- A part's key is its place in the note, so a section put in or taken out shifts the keys.
  - `run.extra["term_texts"]` keeps a digest of each given part's text. After a shift, only a new text is sent.
- The card shows "working" only on a part the session was given. He can still edit any other.
- With no new part, Start says the card already has a run.
- Without this, Done would close a part the session never saw.

## The automatic note runs on its own

Its overseer (`term/autopilot.py`): `DOCS-term-autopilot.md`.

## `errors/close.py`

- Since `a4dee20`, the board does not shut a fixed `ticket`.
- So the board ends a `ticket` card's first prompt with this line:
  `<program> --root <run root> <card> <name>...`
- `packages/board` makes the Dart program: `close_tickets`.
- The Python module `todoimpl.errors.close` does the same job without it.
- The tool shows an error when the todo app is down.
- Each `<name>` names a box tag (`6bb3e5b5-0`), a part key or a `<card>-<n>` child.
- The tool ticks the box or shuts the part.
- Then `errors/shipmark.py` sets each `Error-Signature:` to `shipped`.
- The tool checks each name first; it skips his own parts.
- The tool leaves the note up; his Done shuts it.
- A card with no part left goes to Done; that ends its tmux.
- His Done on the note ticks each box and sets each key to `shipped`.

## What the card shows

- `~/.claude/settings.json` starts the hook `scripts/term_status.sh`.
- The script starts a Dart program: `packages/run_hooks/lib/src/status.dart`.
- It runs on five hook events: `SessionStart`, `UserPromptSubmit`, `Stop`, `Notification`, `SessionEnd`.
- It writes `<run>/term.json`: the session id, the transcript path, the last stop and the last ask.
- Only a `SessionStart` (a start, a resume, `/clear`, a handoff) changes the session it names.
  - A handoff in the same pane leaves the old `claude` alive. No event of it changes the file (`stale`).
  - ba5c3ff1-0: its idle notification, 60 s on, took the card back to the old transcript. "Says done" showed in Needs you while the new session worked (2026-12-24).
  - One exception: the named transcript is gone 30 s after the start. Then an event of a session whose transcript is there takes over.
  - A file hijacked before this fix stays so until the next `SessionStart`.
- His own sessions lack `TODOIMPL_RUN_DIR`, so the shell skips the hook there.
- A `claude` that the card's session starts (a live test) inherits that variable, so the hook also looks at the processes above it (`own`) and ignores a nested one.
  - c37edd04-0 followed a deleted test session: Working with an empty sheet for 9 h (2026-12-23).
  - `status.read_term` repairs a `term.json` that names a deleted transcript: it takes the newest one of the card's worktree.
- `term/watch.py` reads each `term` card each 3 s.
- It keeps what it reads in `state.extra["term"]` and tells the page.
- `DOCS-term-status.md` shows how the board picks `Working` or `Needs you`.
- A session that says it is done only claims it: its card is "Says done", in Needs you.
  - kuhy, 2026-12-15: "I think 'Finished' column is stupid, instead when session CLAIMS it is done/finished
    user should check it out ... and either say a magic word 'yes we are done' or click on 'Done'".
  - The drawer shows the session's transcript: its last prompts, replies and tool calls, not the note text.
    `/api/task/<id>` gives the terminal session's id as `session_id` (`board.session_of`).
    After a handoff, `previous_session_id` (`chain.previous`) is shown above it.
  - He checks it, then clicks Done manually, or sends it more.
  - Or he types `yes we are done` into the session (`term/doneword.py`; "Yes, we're done!" counts too).
    The status hook stamps `done_word_at` in `term.json`. `term/doneclose.py` sees it within 3 s
    and runs Done manually, as his click does. Any other prompt clears the stamp.
  - It pings the phone like any Needs you card.
  - The app draws it with the flag, never the Done check (`cardStatusIcon`).
- A heading that hands him work, such as "**Manual steps (only one):**", brings the lines under it.
- Its card line shows the last line that Claude wrote.

## Every card in one format

kuhy (2026-12-14): "I want ALL of the tasks to ALWAYS use the same format", the format of his own session cards.

- A task card is drawn as a session card (`app/lib/ui/board/card_tile.dart`).
  - It shows the status chip, the terminal icon, the title, the card line, and the repo ("no repo") with its age.
- The task drawer is drawn as a session drawer (`app/lib/ui/board/card_sheet.dart`).
  - Its bar holds Open in terminal, Copy attach command, Start, Done and Delete (Cancel or Won't do), and Close.
  - Done and Delete arm on the first click and post on the second.
  - Every button is one of the card's server actions, and a disabled one carries the server's reason.
  - Its head is the title and one line: status, repo and model.
  - Its body is the transcript of the card's session: `session_id` of `GET /api/task/<id>`.
  - `GET /api/sessions/<id>/transcript` finds a board session's file under `~/.claude/projects/*/<id>.jsonl`.
  - A card with no session yet (Backlog) shows its note, and model and priority pickers in place of the message box.
  - Message to Claude and Send type into the session, as the card's `send` action does.
- The old tabs (Plan, Diff, Live check, Checks, Details), the ask buttons, the part editor and the umbrella block are gone.
  - The tracking view still opens at `#umbrella=<id>`.
- The phone app follows (`app/lib/ui/board/card_tile.dart`, `card_sheet.dart`).
  - A task tile is a session tile: title, repo, the status glyph and the terminal glyph.
  - The task sheet is a session sheet: title, meta line, transcript (`TranscriptView`, relay kind `session_transcript`),
    message box with send, and the card's actions.
  - The app draws the marks in Claude's text (`reply_text.dart`).
    - It shows bold text, lists, code and links.
    - It shows your text and the tool text as plain text.
    - `Links.kt` starts the web browser of the phone for a link.
  - The sheet of a card that takes messages is slim: `DOCS-term-slim.md`.
  - A card with no session yet shows its note, and the model and priority pickers in place of the message box.
  - The full-screen detail page and its tabs, asks, part editor, spec answers and umbrella view are gone.

## Trust

- Claude asks to trust each new folder, but `/home/kuhy` has his trust.
- That trust holds for each folder in it.
- So no worktree in `~/.cache/todoImplementer` asks.

## His own sessions (one view)

- Each of his own open sessions is a card on the board: `DOCS-term-sessions.md`.
