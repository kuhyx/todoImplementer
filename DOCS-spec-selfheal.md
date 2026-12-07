# todoImplementer spec: what heals or tests itself (permission blocks, turns outliving the server, phone criteria)

Split out of `DOCS-spec.md` (stage machine, status, actions, endpoints, cards, run dirs, sessions, usage, autonomy).

## Permission blocks heal themselves

kuhy, 2026-11-06: a turn stopped by a permission, not by a real question, is never left for kuhy first. The stream
parser collects the final `result`'s `permission_denials` and hook errors; a denial is terminal when no tool call
succeeded after it, and only terminal denials of a turn that did not end on `D:` or `Q:` count.

1. Auto-allow. `runner/permissions.py` maps each denial to a narrow rule: Bash gets `Bash(<first 2-3 plain words>:*)`
   per simple command (exact for `python -c` code), Edit/Write `Edit(//<abs path>)`, Read, the exact MCP tool name,
   `WebFetch(domain:)`. Rules are learned in `$TODOIMPL_HOME/allow.json` (global, per repo, per task), passed as
   `--allowedTools`, logged as an activity event, and the same stage reruns with a resume prompt, 2 times at most.
2. Never-list, only while no session policy file exists: git push (a hard deny, not a gap), sudo, chattr, system
   `systemctl`, `rm -r` outside the worktree and run dir, curl-to-shell, `~/.claude/settings*` and hooks, writes
   outside the worktree and run dir, `.git/`, secrets, MCP tools that send, delete or update. Hook blocks and
   "cannot be auto-allowed" refusals are never allowed by a rule.
3. Needs you, kind `permission`: `needs.command` is a one-liner that works from any directory (`cd <abs> && ...` for a
   blocked Bash call, a `jq` command on `~/.claude/settings.json` for a rule), kept in `extra["permission"]`. `go`
   runs it as kuhy (55 s cap, no terminal; disabled with "needs a terminal: copy it" for sudo, ssh, pacman...),
   puts exit code and output tail in the feed and reruns the failed stage on exit 0. `copy-fix` copies it; `rerun`
   ("Done, rerun") reruns after kuhy ran it in a terminal. A card with no command (a hook block) offers Retry.
4. Sensitive files. Claude Code's own "sensitive file" refusal (`decision_reason_type: safetyCheck`) is not lifted by
   the permission mode, and a hook could lift it but `disableAllHooks` is gone. Inside the
   worktree it is answered with advice and a rerun: write the file with a Bash command (patch or python). Under a
   session policy the implement prompts always carry that advice.
5. Session policy `~/.config/todoImplementer/session-policy.json` (`$TODOIMPL_POLICY`): `permission_mode` (default
   `acceptEdits`), `add_dirs` (default none, `~` expanded), `disable_hooks` (default false; no
   effect: sessions always carry one `--settings` hook, `runner/hooks/shrink_read.py`, which hands `Read` of an
   image over 1000 px a shrunk copy under `~/.cache/todoImplementer/shrink/`), `deny` (null or missing = the built-in
   `git push` list, `[]` = none; the read-only role keeps its Edit/Write deny). A missing file keeps today's
   behaviour; an invalid one is ignored with a feed warning; a valid one lifts the never-list in item 2.

## Turns outlive the server (T1817)

Why: kuhy edits, restarts and deploys this server while sessions run, so nothing a turn needs may live in the
server. Each turn is `python -m todoimpl.runner.turnhost <run_dir> <stem>`, launched as its own transient unit
(`systemd-run --user --collect`, `KillMode=control-group`; `TODOIMPL_TURN_LAUNCH=direct` is a detached child, for
tests only). A transient unit does not inherit the server's env (probed: no `CLAUDE_*` arrives), so argv, cwd and
env travel in `<stem>.invoke.json` (mode 0600, deleted by the host). The host runs claude in its own session with
stdout going straight into `<stem>.stream.jsonl` (a file, not a pipe: no reader has to exist), records
`{unit, pid, start, stem, role, host_pid}` in `turn.pid`, and writes `<stem>.exit.json` when claude exits. No shell
wrapper: bash reads a script as it runs, so an edit would corrupt a live turn; the host imports everything up front.

The server only tails the stream (50 ms polls) and finishes when the exit record exists and the stream is read.
After a restart `Engine.recover` queues every run with a recorded turn, and `run_turn` adopts it before anything
else: a live turn is re-read (the feed is not replayed past `.fed`), a finished one is consumed from its files, a
host that is gone without an exit record is a lost turn (error line, then the usual "killed" resume), and a
record without a stem (pipe-spawned by the old server) is reaped once. A turn of another role than the one asked
for is waited for, charged, its result dropped, then the asked turn runs. Cost and session are applied once:
`extra.consumed_turn` is saved in the same write. The one window left is a crash after that save and before the
stage saves: the stage then reruns its turn (cost not doubled). Cancel stops the unit (`systemctl --user stop`;
direct launch: the recorded process group); `Engine.close` makes drives let go without signalling a turn.
`scripts/deploy.sh` checks `/version` reports `git rev-parse --short HEAD`. It restarts the unit only when the board
serves another build, is not active, the preview unit is, or a unit file changed; `--restart` forces it (T2513).

## Phone criteria test themselves (kuhy, 2026-11-08)

A board session never needs kuhy at the phone. Criteria that need the Pixel are built once and tried on the
emulator, then staged in `phone_ready.json` (`A: phone:` rests the card until the Pixel shows). With the Pixel in,
the live check runs on the session's own slot, in parallel with other runs: `phone_slot.sh acquire` (private
`com.kuhy.slotN`), `phone_deploy.sh --slot` (sandbox RTDB namespace `SYNC_NAMESPACE`, no icon, muted), steps on its
own virtual display via `phone_vd.sh`, `phone_slot.sh release`. Never over kuhy's app, never the real screen.
Feel/audio criteria are `[~] skipped: needs a human sense` and never block; the note can ask for an `after ship` row.
Runner side (`runner/phone.py`, `hands_nudge`): when a live-check turn ends on an `A:` asking kuhy to tap, open,
look, plug, pause or feel, ONE runner nudge turn tells Claude to do it on its slot; a second ask rests as Needs you
with the ask text. An unattached `A: phone:` (the cable wait) and an attached one (a lost phone) are never nudged.
The server also checks `adb devices` itself (kuhy, 2026-11-19): a turn that ends `A: phone:` with the Pixel already
listed as `device` (emulators beside it do not matter) goes straight back to the session on the attached prompt,
once; a Send to a waiting card does the same, and the watcher (5 s) resumes any card that waits while the Pixel
shows. `phone_ready.json` is applied in implement and live-check turns only: a spec or plan turn never re-parks.

A plain `A:` line can name a lost Pixel with no `A: phone:` tag.
Then `phone.gone_line` asks `adb devices` too (`T2679`).
A list with no Pixel makes the board park the card on the phone.
The poll starts the card once more when the Pixel comes back.
