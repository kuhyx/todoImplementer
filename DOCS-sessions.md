# Manual sessions (CHANGE 6)

The `/sessions` page is gone (2026-12-14): open sessions are cards on the board now (DOCS-term.md, "His own sessions").
The API below stays for the phone app.

kuhy asked (2026-11-11) to move the Sessions tab of control-panel here: the list of every Claude Code session he started by hand that is not done
yet. todoImpl runs headless `claude -p` sessions itself and did not track the manual ones. control-panel loses its tab in a separate commit, after
kuhy confirms parity. The page is text-free (icons and numbers; words only in `title` and `aria-label`, textgate); session titles, prompts and
replies are his own content and stay text.

## Layout

| Part | Where |
|---|---|
| Page | gone: session cards on the board (`web/src/components/session-card.ts`, `session-drawer.ts`, `web/src/sessions/`) |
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

## Talk to a session from the phone or the board

In `DOCS-sessions-talk.md`.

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
