# The board shows the sessions of each device

kuhy wants all his sessions on one board (2026-12-24).
One PC runs the board (`DOCS-resilience.md`).
Each other device sends the board its Claude Code sessions.
The board shows them as cards and rows.
A small sign on the card names the device.

## The device sends its sessions

The repo `claude-config` holds this part.

- Claude Code runs `hooks/board_push.sh` as a hook.
- The file `settings.json` lists the six events that run it.
- It starts `scripts/board_push.py` and does not wait for it.
- `PostToolUse` starts it at most once in 30 seconds.
- The hook skips the PC that runs the board.
- It skips the board's own sessions too.
- `board_push.py` sends the new whole lines of each transcript.
- It also tells the board which sessions work now (`busy` or `idle`).
- It sends no request when it has no new lines.
- The first push sends the old sessions, up to `500 MB`.
- It skips `claude -p` sessions and the files in `subagents/`.
- When the network fails, it waits 10 seconds and tries again.
- Then it waits 60 seconds and tries the last time.
- Then the next hook sends the lines.
- It keeps its notes and its last error in `~/.cache/todoImplementer/board-push.json`.

## The board keeps a copy

- `http/device_push.py` serves `POST /api/devices/push`.
- It takes `32 MB` at most, and it works at night.
- It checks the push key; the key fits just this one route.
- `sessions/devices.py` keeps the copy in `~/.cache/todoImplementer/devices/<device>/projects/`.
- The copy has the same shape as `~/.claude/projects`.
- The board adds new text just at the end of the copy.
- It tells the device where the copy ends.
- So one more push heals lost notes or a lost file.
- The board trusts `busy` for 2 hours, then it shows `idle`.
- After 24 hours it drops the state.
- kuhy can read and mark these sessions on the board.
- The board blocks `Send`, `Resume`, `Move` and `Delete`, and it names the device.

## All devices share one key

- Each device keeps the key in `~/.config/todoImplementer/push.key` (mode `0600`).
- A device with no key asks the private repo `kuhyx/claude-config` for `BOARD_PUSH_KEY`.
- It does the same when the board turns its key down.
- You change the key in two steps.
- You write a new file on the board's PC.
- You run `gh variable set BOARD_PUSH_KEY -R kuhyx/claude-config < push.key`.

## A new device needs no work

- It needs `claude-config` in `~/.claude` and a GitHub sign in.
- Its first session sends all the old ones.
- The board does not show cloud sessions of the Claude app (`claude.ai/code`).
- Claude keeps those in the cloud, so no device has their files.
