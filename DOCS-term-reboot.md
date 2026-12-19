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
  - A turn the reboot cut (a prompt with no Stop after it) gets a note to carry on from where it stopped.
    An idle session just resumes.
  - The card's log says "The PC restarted: its terminal session resumed".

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
