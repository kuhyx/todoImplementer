Part of DOCS-sessions.md (manual sessions), split out to keep each file under 15000 bytes.

# Talk to a session from the phone or the board

Read, continue and start sessions from the app's Sessions tab and, on the board, a session card's drawer (part c519e970-2; the web Sessions page is
gone, DOCS-term.md "His own sessions"). Both use
the same routes, so the two stay in step.

- **Transcript.** `GET /api/sessions/<id>/transcript?before=<offset>` gives one page read back from the newest entry,
  and `?after=<offset>` gives what was written since (relay kind `session_transcript`; `sessions/transcript.py`).
  Entries are prompts and replies in full, and tool rows. A tool row shows its input in full and its output cut at
  4,000 characters with `cut: true`. A sub-agent call is one row holding only its prompt and final result. A
  sub-agent run in the background first answers with a launch notice. Its final result comes later, and the
  last one in the file replaces the notice in the row. It is a `<task-notification>` or an `<agent-message
  from="<agentId>">` hand-back. A notice names the call, or only its `<task-id>`: a resumed agent's notice names
  the SendMessage call, and one "didn't finish" notice can name several agents. A task-id or hand-back is matched
  to the call by the `agentId:` line of the launch notice. A killed or stopped agent's notice has no result and
  shows its summary. A notice that only points to the hand-back counts for nothing. The session may hold such a
  message only in a `queued_command` attachment or a `queue-operation` enqueue, and these count the same. The
  launch notice itself is never shown: until a result comes (the agent still runs, or was killed before it
  answered), the row reads "Running in the background: no report from this agent yet." A message kuhy typed while a turn ran is
  only a human's `queued_command` attachment, written when the turn takes it in at its next step, and shows as his
  prompt (kuhy, 2026-12-16: "it usually does NOT show what I send"; read in `sessions/transcript_records.py`).
  Until then the page and the app show the message just sent last, dashed, "Sent: Claude takes it in at its next
  step", and a newly read prompt holding it takes it off. Thinking shows where the session kept its text; empty thinking blocks and
  hook, meta and system records are dropped. The app polls `after` every 3 s; the page long-polls
  `after=<end>&wait=1`, which the server holds until a whole new line is written (it stats the file every
  100 ms, at most 20 s) and asks again at once, so a new line shows as soon as Claude writes it (kuhy,
  2026-12-15: "just watch it"). Both read only while the view is open and the session's turn runs. Opening it marks a finished phone or page turn as seen.
- **Send** (`POST /api/sessions/send`, `{id, text, images?}`, kind `session_send`) runs `claude -p <text> --resume
  <id>` in the session's own cwd. A session whose interactive claude runs in a pane of the board's tmux (a card's
  `ti-<card>`, or `ti-s-<id8>`) starts no turn: the text (and the image paths) is typed into that pane as a paste and
  Enter (`term/keys.send`), and mid-turn Claude Code queues it, as when kuhy types (kuhy, 2026-12-14: "i would like
  those sessions to be runnable and interactable through the app"). The sheet then reads the transcript on while
  that claude is busy. **New** (`POST /api/sessions/new`, `{repo, model, text, images?}`, kind
  `session_new`) runs `--session-id <fresh uuid>` in the repo's own checkout `~/src/<name>`, never a board worktree.
  **Stop** (`POST /api/sessions/stop`, `{id}`, kind `session_stop`) stops the turn's unit, and the transcript keeps
  what was written. Every POST passes `check_post`. Contract: `contracts/sessions.schema.json`.
- **How a turn runs** (`sessions/phoneturn.py`). It uses kuhy's normal claude setup, as a hand session does, with
  none of the board's lean flags. Only the typed text goes to Claude, followed by the attached images' file paths
  (copied to `<run dir>/inbox/` as a card's attachments are). Still applied from the board: the session's last model
  (a new session gets the picked one, and continuing shows it as a read-only chip), `claude.turn_env` (shims, build
  queue), the board's permission mode, and a transient unit in the capped board slice. Its files go to
  `<run root>/sess-<id8>/`, so the usage page counts its cost like a board turn's. These turns run outside the
  board's slot count.
- **In his own terminal** (`sessions/takeover.py`; kuhy, 2026-12-19: "i dont care that session started or is running
  in terminator on pc, todo implementer from phone should be able to access it and send stuff to it"). The board
  cannot type into a terminal it does not own: the kernel's TIOCSTI is off and ptrace is scoped. So Send moves it:
  - Only a claude doing nothing moves. Its session file says `idle`, and only its MCP servers run under it: no Bash
    tool shell, no background command, no `agent_watchdog` of a running subagent. While it works, Send is grey with
    "Claude is working in Terminator on the PC: Send takes it over once it stops".
  - That claude gets SIGTERM, as the context gate's in-place handoff sends. It then resumes in `ti-s-<id8>` with the
    text: `claude --model <its model> --resume <id> <text>` through his wrapper, as a quit session does.
  - The old terminal gets a line naming the attach command. A Terminator window opens on it on his display, as Open
    does (not for ssh, nor in the night lockdown). From then on Send is a paste, Open shows it, and it survives a reboot.
  - With no pid known it is only named: "it runs in <terminal> on the PC: type there".
- `sessions/remote.py` sends the text to a session on a device (`DOCS-sessions-devices.md`).
- **Guard** (`sessions/sendguard.py`). The list's `send_ok`/`send_reason` and the route ask the same guard, in order:
  a live claude outside the board's tmux that works now (above; one in a board pane passes at once, as a paste
  starts no turn), "its folder <path> no longer exists", "it went on in <continuation title>" (the row
  links to the continuation), "a turn is already running", "3 phone turns already running", and then the allowance
  gate a high-priority card meets (`usage/hold`, the plan limit), with its own reason. The night refusal stays in the
  relay worker, so it applies to the phone only. A send the phone queued offline keeps its phone-made id, so it is
  delivered once, and the guard is asked again on delivery. A refused send (unless a turn runs) becomes the
  session's failed turn, already seen, so its tile's failure glyph names the reason even when no sheet was open.
- **Listing** (`sessions/phonestore.py`, `<run root>/sessions-phone.json`). The ids a phone or page turn started or
  sent to are always listed, whatever their entrypoint (a headless `sdk-cli` session would be skipped otherwise).
  Board card runs stay hidden. A running turn shows `running`. A finished one shows "waiting for you" until kuhy
  sends again, marks it or opens its transcript once. A failed one (for example "Prompt is too long") shows the
  failure glyph with the reason, and no new session is started. A `cont-auto-<id>` row shows the title of the
  session it continues with a continue glyph, and its details keep the `cont-auto-<id>` name.
