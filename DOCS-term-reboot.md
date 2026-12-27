# Terminal sessions after a reboot

Board cards run in `tmux -L todoimpl` (DOCS-term.md); a reboot ends that server and every session in it.

## Board cards

- A reboot ends the tmux server and each `ti-<card>` in it (kuhy, 2026-12-19: "fill those limits up too").
- When the server starts, `term/revive.py` resumes the session of each card at stage `term` that has lost
  its tmux session: `claude --resume <id>` in its pane, as `term/driver.resume` does.
  - A claude that quit leaves a dead pane (`remain-on-exit`), and Done ends the stage.
    So a missing session means the tmux server went away.
  - A deploy or a board restart keeps tmux, so they revive nothing.
  - A claude he quit himself (`end_reason` `prompt_input_exit` in `term.json`) stays ended.
  - The board sends a note to a session that was at work.
    The note says to check its side jobs, then go on.
    A session at rest gets no note.
  - The card's log says "The PC restarted: its terminal session resumed".

## The board brings back a dead session

The watch calls `killed` and `comeback` in `term/revive.py`.

- On `2026-12-24` at `11:38` the cards hit the RAM cap of `todoimpl.slice`.
  - The `OOM killer` shot a build and a fake phone.
  - Each one shared a `tmux` scope with a card.
  - With `OOMPolicy=stop`, `systemd` then shot the rest of that scope, `claude` too.
  - Four cards at work then showed `the session ended: Send resumes it`.
  - He saw that they had not (`21b9c44a-0`).
- Now `tmux-spawn-.scope.d/50-oom.conf` sets `OOMPolicy=continue` for each such scope.
  - So the cap ends just the build, and the session sees `exit 137`.
  - `scripts/deploy.sh` puts that file in place.
- If `claude` dies too, the board starts the session again `15 s` past its death.
  - The card stays in `Working` and its line gives the time.
  - The board waits `60 s` for the next start in that hour, then `300 s`.
  - Past three starts, the card shows him why the board gave up.
  - A session at work gets a note to check its work and go on.
  - A session at rest gets no note.
  - The watch keeps the last state it read, and `working` means at work.
  - A last turn with no end means the same.
  - A `Stop` does not prove rest: a hook may send the session on.
- The board does not start a session that he quit.
  - Then `term.json` has `prompt_input_exit` as its `end_reason`, plus an `ended_at`.
  - An old session may have left that `end_reason`, so the board needs both.
- `Cancel` and `Done` end the `tmux` session, so the board finds no dead pane.
- A `Send` starts a dead session at once.
  - While the board starts one, it holds his text till the box is up.

## His own sessions

- His terminal `claude` runs in the board's tmux too (kuhy, 2026-12-19). His zsh wrapper
  (`~/.oh-my-zsh/custom/claude-tty-fix.zsh`) starts it in a session `ti-s-t<epoch>-<pid>` and attaches.
  - Closing the window only detaches. The session runs on, and the board shows it in a board pane:
    Send pastes into it and Open shows it again.
  - The tmux prefix and status line are off, so his keys all go to Claude. `CC_TMUX=0` turns it off.
- After a reboot, cc-token-lens `cc_revive.py` (hooks SessionStart and SessionEnd, a login autostart) brings back
  each of his sessions he had not closed. That includes a `ti-s-<id8>` the board started and one in a detached window.
  - One the board started comes back detached as `ti-s-<id8>`. The rest open in Terminator, and the wrapper puts
    them in tmux again.
  - A session he marked Done here stays closed.
- An old shell still runs the old `claude` code.
  - In that shell, `PATH` puts `~/.local/share/foss-audit/shims/claude` first.
  - That file takes the call and starts the new `claude` in a fresh `zsh`.
  - The new `claude` puts the call in `tmux` too.
  - `testsAndMisc` holds its source: `linux_configuration/zsh/claude-old-shell-shim.zsh`.
  - At the next boot each shell is new, so it wipes its own file.
- A test turns off a fake PC, not his (kuhy, 2026-12-19).
  - `testsAndMisc` holds it: `linux_configuration/tests/test_claude_reboot_sandbox.py`.
  - Each boot gets its own `unshare` box, `CC_TMUX_SOCKET` and `CC_REVIVE_BOOT_ID_FILE`.
  - The test kills that box at once, so no hook runs.
  - The next box then runs `cc_revive.py boot`, as a real boot does.

## A session the context cap handed off

`term/capped.py`. At the cap `cc_continue_gate.py` writes `~/.claude/handoff/auto-<session>.md` and starts the
continuation in place; the capped session refuses every later prompt and puts it back in its input box. When
`term.json` still names such a session `SETTLE` (120 s) after its handoff (the continuation never came up),
Send does not paste into it or `--resume` it: the pane is ended and a fresh `claude` starts on
`Implement <handoff>` with the message under it; revive and cutover resume the same way (`driver.resume`).
0a14297a-0, 2026-12-22: four sends with images sat in the capped session's input box ("they never landed").

The continuation can take minutes: its launcher (`cc_continue_launch.py`) first waits, up to 15 min, for the capped
session's background agents to hand off. `capped.pending` = the handoff is younger than `SETTLE`, or its launcher
still runs (at most `WAIT`, 20 min). Until then:
- The card, or his own session's card, is Working: nothing waits for him.
- A Send is held in `<run dir>/term-held.json` (`term/held.py`), so a deploy keeps it. The watch (3 s) pastes it into
  the new session once its input box is empty, 60 s after its start at the latest. More than one go as one message.
- If no new session comes, the held text starts it, as any Send to a capped session does.
- Start after Cancel puts it in the new session's prompt.

21b9c44a-0, 2026-12-24: the card sat in Needs you for 2.5 min ("thars funny now YOU are in needs me category"). His Send
then ended the pane with its two agents and started a session; the launcher opened its own, so two did the same work.

A pane whose keyboard a bare shell reads (`term/shellpane.py`, `term/deliver.py`) takes no typing either: Send ends it, and the claude
beside it, then resumes the session with the message; a model or effort pick is kept for that resume. The cap's
takeover left such panes: tmux resumes a stopped pane process at once, so the shell ate the Enter of every paste
(21b9c44a-0, 2026-12-22). The takeover now leaves tmux panes alone and opens a tmux window.

## The board shuts old windows

- At its cap, a session may give its work to a new `tmux` window.
- The old `claude` stays in its old window and holds RAM.
- On `2026-12-24` one card had 21 such windows, with `2 GB` in RAM and swap.
- So `term/leftovers.py` looks at each card once a minute and shuts them.
- It shuts a window when all of these hold:
  - The session gave its work to the next one at least `20 min` back.
  - It rests, and it runs no build.
    Each `claude` keeps an `MCP` server, so that one does not count.
  - The card shows a new session in some other window.
- The board keeps the text, so `claude --resume` still brings the session back.
