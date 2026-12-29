"""Settle each session's status by whether its claude still runs (kuhy, 2026-12-07).

Sessions no longer end on a status tag (`D:` `Q:` ...), so most rows read "untagged" and the page filled with
sessions that were done long ago or had run out of context and gone on in a `cont-auto-<id>` session. kuhy
wants the page close to empty: each session done or abandoned, the one or two that still run left open.

Claude Code writes `~/.claude/sessions/<pid>.json` for each live claude (`sessionId`, `kind`, `procStart`, and
`status`: busy, idle, or waiting, which is at a prompt of its own, `waitingFor` "permission prompt"). A file
counts only while that pid lives with the same start time, so a stale file of a dead claude (a reboot, a kill)
counts for nothing. No model and no network: a handful of small reads.

- `cont-auto-<id>` names the session the context gate started for `<id>`: `<id>` is `continuing`, live or not.
- A live session keeps its tag; with none it is `running` while busy and `untagged` (waits for kuhy) while idle.
- A dead session keeps a `done` or `continuing` tag. Else its last turn decides: one that finished
  (`Session.ended`) is `done`, one cut off mid-work or never answered is `abandoned`.
- A transcript written in the last `FRESH_SECONDS` counts as live too: claude may not have written its file yet.
"""

from __future__ import annotations

import dataclasses
import json
import re
import time
from typing import TYPE_CHECKING, Any

from todoimpl.tokens_api import paths

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.sessions.parse import Session

ABANDONED = "abandoned"
FRESH_SECONDS = 120
_CONT = re.compile(r"^cont-auto-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$")
_KEEP_WHEN_DEAD = frozenset({"done", "continuing"})


HEADLESS = frozenset({"-p", "--print"})
STATES = frozenset({"busy", "waiting"})  # any other status is a claude at rest: idle


def _headless(pid: int, proc: Path) -> bool:
    """Say whether the claude at `pid` is a `claude -p` turn (a board or phone turn), not one in a terminal.

    Its session file says `kind: interactive` all the same, and `entrypoint` is inherited from the env
    (`CLAUDE_CODE_ENTRYPOINT`), so a terminal opened from a board turn's env reads `sdk-cli` too: argv decides.
    """
    try:
        args = (proc / str(pid) / "cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    return any(a.decode(errors="replace") in HEADLESS for a in args[1:])


def sessions_dir() -> Path:
    """Where Claude Code keeps one file per live claude."""
    return paths.user_path(".claude/sessions")


def _start_time(pid: int, proc: Path) -> str | None:
    """Return field 22 of /proc/<pid>/stat (the start time), None when the pid is gone."""
    try:
        raw = (proc / str(pid) / "stat").read_text(encoding="utf-8")
    except OSError:
        return None
    fields = raw[raw.rfind(")") + 2 :].split()
    return fields[19] if len(fields) > 19 else None  # noqa: PLR2004 - stat field 22, after pid and comm


def running(folder: Path | None = None, proc: Path | None = None) -> dict[str, str]:
    """Return {session id: busy|waiting|idle} of each live interactive claude (in a terminal, not `claude -p`)."""
    return {sid: state for sid, (_, state) in processes(folder, proc).items()}


def processes(folder: Path | None = None, proc: Path | None = None) -> dict[str, tuple[int, str]]:
    """Return {session id: (pid, busy|waiting|idle)} of each live interactive claude (one in a terminal)."""
    from pathlib import Path  # noqa: PLC0415 - runtime only here

    folder = folder or sessions_dir()
    proc = proc or Path("/proc")
    found: dict[str, tuple[int, str]] = {}
    try:
        files = list(folder.glob("*.json"))
    except OSError:
        return found
    for path in files:
        try:
            data: Any = json.loads(path.read_text(encoding="utf-8"))
        except OSError, ValueError:
            continue
        if not isinstance(data, dict) or data.get("kind", "interactive") != "interactive":
            continue
        pid, sid = data.get("pid"), data.get("sessionId")
        if not isinstance(pid, int) or not isinstance(sid, str):
            continue
        start = _start_time(pid, proc)
        if start is None or (data.get("procStart") is not None and str(data.get("procStart")) != start):
            continue
        if _headless(pid, proc):
            continue
        state = data.get("status")
        found[sid] = (pid, state if state in STATES else "idle")
    return found


def continued(sessions: dict[str, Session]) -> set[str]:
    """Return the ids some `cont-auto-<id>` session continues."""
    return {m.group(1) for s in sessions.values() if (m := _CONT.match(s.title))}


def status(session: Session, live: str | None, gone_on: bool) -> str:
    """Return the status the page shows for one session."""
    if gone_on:
        return "continuing"
    if live is not None:
        if session.status != "untagged":
            return session.status
        return "running" if live == "busy" else "untagged"
    if session.status in _KEEP_WHEN_DEAD:
        return session.status
    return "done" if session.ended else ABANDONED


def settle(
    sessions: dict[str, Session], live: dict[str, str] | None = None, now: float | None = None
) -> dict[str, Session]:
    """Return the sessions with their settled status (copies; the scanner's cache stays as parsed)."""
    live = running() if live is None else live
    now = time.time() if now is None else now
    gone_on = continued(sessions)
    out: dict[str, Session] = {}
    for sid, s in sessions.items():
        state = live.get(sid)
        if state is None and now - s.mtime_ns / 1e9 < FRESH_SECONDS:
            state = "idle" if s.ended else "busy"
        settled = status(s, state, sid in gone_on)
        out[sid] = s if settled == s.status else dataclasses.replace(s, status=settled)
    return out
