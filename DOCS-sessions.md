# Manual sessions (CHANGE 6)

kuhy asked (2026-11-11) to move the Sessions tab of control-panel here: the list of every Claude Code session he started by hand that is not done
yet. todoImpl runs headless `claude -p` sessions itself and did not track the manual ones. control-panel loses its tab in a separate commit, after
kuhy confirms parity. The page is text-free (icons and numbers; words only in `title` and `aria-label`, textgate); session titles, prompts and
replies are his own content and stay text.

## Layout

| Part | Where |
|---|---|
| Page | `/sessions` (`web/src/pages/sessions.astro`, `web/src/sessions/`), reached by the terminal icon link next to the usage link on the board |
| Scan | `server/todoimpl/sessions/` (`tags` = status tag regex, `parse`, `scan`, `markstore`, `api` = the GET body) |
| Mutations | `sessions/resume.py`, `mark.py`, `delete.py`, `handoff.py` (+ `handoff_text.py`, `movable.py`, `origin.py`), `lookup.py` (the shared id guard), `commands.py` (command seam), `router.py` (name to handler) |
| State | `sessions/activity.py` (tool facts of a transcript), `sessions/state.py` (probes and the answer), `GET /api/sessions/state` |
| Routes | `http/sessions.py`: `GET /api/sessions`, `GET /api/sessions/state`, `POST /api/sessions/<resume|mark|delete|handoff>`; contract `contracts/sessions.schema.json` |
| Tests | `tests/sessions/` (ported from control-panel), `tests/http/test_http_sessions.py`, `web/src/sessions/*.test.ts` |

## Rules carried over

- **What is listed.** Top-level `*.jsonl` of `~/.claude/projects/*/`, entrypoints `sdk-cli` and `sdk-py` skipped (the board's own runs).
  Status from the last assistant text: the long tags and the one-letter `D:` `R:` `Q:` `A:` `C:` (the regex of `~/.claude/hooks/status_tag_stop.py`,
  working-tree version of control-panel's `_status.py`), `continuing in new session` anywhere, a prompt typed after the reply makes it untagged.
  `group` is the server's urgency rank (needs_action, question, untagged, running, done or continuing); the list arrives sorted by it, newest first.
- **Marks.** `~/.claude/session-status.json`, unchanged, so existing marks carry over; written by tmp + rename.
- **Guard.** An id must be a canonical lowercase UUID of a scanned session; cwd comes from the transcript, never the request; bulk is all-or-nothing
  and one bad id refuses the lot. Resume allows at most 5 ids. Delete never unlinks: it moves to `~/.claude/projects-trash/<date>/<dir>/`, refuses
  an id written in the last 10 minutes, a symlink or a path outside `~/.claude/projects`, and an occupied trash slot.
- **Auth.** The four POSTs run after `check_post` (same-origin Origin and the CSRF token), like Ship, because this server is reachable through
  Caddy and Google sign-in; control-panel is loopback only. A refusal by the guard is HTTP 200 with `refused: true` (the guard working); bad
  JSON is 400, a bad Origin or token 403.

## Closed sessions

Claude no longer ends a reply with a status tag, so the page filled up with old sessions.
kuhy asked on 2026-12-07 for a page that is close to empty.
The server now checks if each claude still runs (`sessions/live.py`).

- A running claude has a file in `~/.claude/sessions`. The file counts only while its process lives.
- A running claude that works shows `running`. One that waits for kuhy shows `untagged`.
- A session that went on in a `cont-auto-<id>` session shows `continuing`.
- A closed session whose last turn ended shows `done`.
- A closed session cut off in the middle shows `abandoned`. It counts as done, and it can still move to the board.
- A transcript written in the last 2 minutes counts as running.

## Resume

Desktop: `systemd-run --user --collect --unit=claude-resume-<id8>-<epoch> --setenv=DISPLAY --setenv=XAUTHORITY terminator --working-directory=<cwd>
-x zsh -lic 'claude --resume <id>; exec zsh -i'`. DISPLAY and XAUTHORITY are read from `systemctl --user show-environment` (checked 2026-11-11:
`DISPLAY=:0`, `XAUTHORITY=/home/kuhy/.Xauthority`), so it works although `deploy/todoimplementer.service` sets neither; the unit's `PATH` has
`/usr/bin` (terminator, systemd-run). On a phone-sized viewport (CSS, max-width 700 px) the terminal buttons are hidden and the copy button stays.
Copy writes the same `cd '<cwd>' && claude --resume <id>` the board's copy-resume uses, but flashes a check on the button instead of a toast.

## Move to board

kuhy asked (2026-11-18) to hand a stalled manual session to the board's default headless mode instead of resuming it
in a terminal. Every row carries `movable` and `move_reason`, computed by the server (`sessions/movable.py`), never
by a page: a row can move when it is untagged, or tagged `R:` with no activity for an hour (`last_ts`, else the
transcript's mtime), and is not done or hand-marked; `A:` and `Q:` wait for kuhy. Its cwd must also be a clone
whose `git -C <cwd> remote get-url origin` is a github.com URL (https or ssh, read as `owner/name`, cached per cwd
for a minute) and the board must have a clone of that repo (`board/repos.py`). git runs only for rows whose status
allows a move. A disabled button carries `move_reason` as its `title` and `aria-label`.

`POST /api/sessions/handoff` takes `{"id"}` or `{"ids": [...]}` (at most 5) and an optional
`"repos": {"<id>": "owner/name"}` for a cwd with no origin, such as `$HOME`; an override needs a local clone. It
runs the same guard as the other POSTs, then refuses the whole batch if any session cannot move, if two share a
title in one repo, or if the repo already has an open part with that title (`NewTaskService.adopt`, one repo listing per session), unless
that part is the session's own earlier task (its body names the session id): then the handoff adopts it, starts
its card and marks the session, so a rerun of a half-finished handoff finishes it (T2047). Then it adds every
new task through `NewTaskService.add` and looks the cards up after (`card_of`: a read of that repo alone, laid over
the board cache, never the in-flight board fetch, which may predate the add: T2046), so a batch costs no board fetch (title = the session title on one line, at most
200 characters; body = `### what`, `### where`, `### done`, `### verify`, `### read first` with the transcript
path, kuhy's last prompt and the end of the last reply quoted line by line so no line can start a card, a fence or
a `done_check:`), presses the card's Start as `POST /api/new-task` does, and marks the session done in the marks
file. When a run holds the card (it is working, on spec questions or shipping) and Start is
refused, the card starts by itself the moment that run ships (`start_when_free`, DOCS-repotask.md, "Cycles").
A create that fails mid-batch, or a card that never shows, reports `Moved n of m` and marks only the sessions
whose card started; a rerun adopts the rest. The answer is the usual
`result`, with one `<id>: note <id8> card <card> started|starts when free|not started` line per session in
`stdout`. The page
and the app show it as a robot icon per row and in the bulk bar; the app sends `session_handoff` over the relay.

## Session state (outside the session)

kuhy asked (2026-12-04) to see, per open manual session and with no model tokens spent, what the session left behind: background jobs and
`systemd-run --user` units still running, CI of the commits it pushed, and errors its tools hit that it could not fix. `GET /api/sessions/state`
(same open GET as the list) answers `{state: {<id>: {jobs, units, ci, errors, running, ci_state, error_count}}, scan_ms, probes, read_bytes}`;
the page asks once per page load (never on the 10 s poll, and the list never waits for it: a cold read of a fortnight of transcripts takes ~6 s).
Rows with nothing to say are left out. The server picks every state word; the page draws icons and counts (words only in `title`/`aria-label`) and, in
the expanded row, one line per job, unit, pushed commit (with its runs as links) and error (kind first, then the tool's own text).

- **Which sessions.** Open (not done, not hand-marked) and written in the last 14 days (`state.WINDOW_DAYS`).
- **Transcript facts** (`activity.py`, read incrementally: a cache entry per file keeps the offset of the last whole line, the next load reads only the
  bytes appended since; lines are found by raw-byte needles and only those are parsed). A job is a `tool_result` whose `toolUseResult` has
  `backgroundTaskId`; a `<task-notification>` for its id ends it (`completed` = done, `failed`, `killed`). A unit is `Running as unit: <name>` in a
  tool result (`--user` units only). A push is a Bash `git push` whose result shows `<old>..<new> branch -> branch` (or a new-branch line); the
  repo comes from its `To github.com:owner/name` line, else the clone's origin.
- **Live probes**, once per load, in parallel, 5 s each, a failure is `unknown` and never a 500: one `systemctl --user show <units>` for all units
  (`running`, `stopped`, `failed`; a collected transient unit is `stopped`); `gh run list --commit <full sha> --repo owner/name` per pushed commit
  (the short sha is widened with `git rev-parse`, else `gh api repos/<repo>/commits/<short>`; the newest 3 pushes); a job with no notification is `running` while a process
  holds its output file open (`/proc/*/fd`, scanned once per load) or the file changed in the last 2 minutes, else `stopped`.
- **CI word** per commit: `failure` (any run failed, timed out, cancelled), `pending` (a run not completed), `success`, `none` (no run), `unknown`. The row shows the newest push's.
- **Cache.** A unit that stopped and a CI commit whose runs all completed are kept for good; a pending one is asked again on the next load;
  a load with an untouched transcript costs stats and the probes of what is still live (`probes` in the answer shows it).
- **Errors it could not fix.** A `tool_result` with `is_error` whose text is billing ("credit balance", "billing", "quota", an
  `isApiErrorMessage` record with `error: billing_error`), a permission denial (`toolDenialKind`, "Permission to use ... has been denied") or an
  archived repo ("repository was archived"). One entry per kind and text; it is dropped once the same Bash command ran again later and succeeded.

## The page

Every column sortable (status = the server's group, idle time, project, title, done mark; shift extends), group rows while unsorted, status chips
with counts, project, idle days, mark and show-done filters, fuzzy search (`usage/table-model.ts`), all in the hash (`#t.s.q`, `t.s.sort`, `status`,
`project`, `older`, `mark`, `done=1`), a 10 s poll that redraws only when the list changed, select with shift range and select-all, a bulk bar
(mark, unmark, copy commands, resume up to 5, delete), an expandable row (cwd, id, last prompt, last reply). The outcome of an action is a
check, lock (refused) or warning glyph whose `title` is the server's summary; delete is two clicks (the first arms it, red, with the count).

## Talk to a session from the phone or the page

Read, continue and start sessions from the app's Sessions tab and the web Sessions page (part c519e970-2). Both use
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
  answered), the row reads "Running in the background: no report from this agent yet." Thinking blocks and
  hook, meta and system records are dropped. The app and the page poll `after` every 3 s, and only while
  the view is open and the session's turn runs. Opening it marks a finished phone or page turn as seen.
- **Send** (`POST /api/sessions/send`, `{id, text, images?}`, kind `session_send`) runs `claude -p <text> --resume
  <id>` in the session's own cwd. **New** (`POST /api/sessions/new`, `{repo, model, text, images?}`, kind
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
- **Guard** (`sessions/sendguard.py`). The list's `send_ok`/`send_reason` and the route ask the same guard, in order:
  "open in a terminal on the PC", "its folder <path> no longer exists", "it went on in <continuation title>" (the row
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

## Why an action is unavailable

A card action the server refuses always names why. A Start on a card that already started (since the phone's or
page's copy was drawn) answers ok with the fresh card instead of a refusal. An action the card does not offer is
refused with the card's state, for example "start isn't offered: the card is shipping". Spec answers with every
field empty are refused with "answer at least one question" (RTDB prunes an empty map, so it arrives as `{}`). In
the app, tapping a disabled action or a failure icon shows the server's reason in a tooltip.

## Defaults chosen (not in the brief)

- `mark` (manual, tag, open) is sent by the server next to `group`, so the page derives nothing about status.
- The age is `5m`, `3h`, `12d` (numbers with a unit letter, no words).
- The cold first scan of ~2000 transcripts takes ~2.3 s (the same as control-panel); later requests ~15 ms.
- The page title is `todoImplementer`; no `noscript` text.
