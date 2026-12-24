"""A session the context cap handed off takes no prompt: its message starts the session that continues it.

At his 120k cap `~/.claude/scripts/cc_continue_gate.py` writes `~/.claude/handoff/auto-<session>.md` and
starts `claude "Implement <handoff>"` in place. From then on the gate refuses every prompt typed
into the capped session ("already continuing in a new session"), and Claude Code puts the text back in its
input box.
When the continuation never comes up (0a14297a-0, 2026-12-22: it left no transcript, so `term.json` kept the
capped id), Send resumed the capped session and every message he sent stayed in that box, images too (kuhy:
"i send two images but they never landed ... there is no sign of my request"). A Send to such a session starts
a fresh one on `Implement <handoff>` with his message under it instead.

The continuation may be minutes away: the launcher first waits for the capped session's background agents to
hand off (`pending`). 21b9c44a-0, 2026-12-24: for those 2.5 min the card read "says done" in Needs you ("thars
funny now YOU are in needs me category"), and a Send in them killed the pane with its agents and started a
session of its own beside the launcher's: two sessions did the same work. Now the card stays Working and a
Send is held for the continuation (`held.py`).
"""

from __future__ import annotations

import os
import time
from pathlib import Path

HANDOFF_DIR = Path.home() / ".claude" / "handoff"
PROC = Path("/proc")
# `<python> <LAUNCHER> <handoff> <cwd> ...`, alive until the new session is up.
LAUNCHER = b"cc_continue_launch.py"
# Seconds the continuation has to take over (and its SessionStart to rewrite term.json) once the handoff is
# written; the launcher writes it again when the last agent has handed off.
SETTLE = 120.0
# The longest its launcher is waited for: it ends the agents itself after 900 s (`CC_CONTINUE_SUBAGENT_WAIT`).
# A launcher that serves a taken-over terminal lives as long as the new session, so its life alone is no sign.
WAIT = 1200.0


def _handoff(session_id: str, now: float | None) -> tuple[Path, float] | None:
    """Return the session's handoff and its age in seconds, None when the cap never ended it."""
    path = HANDOFF_DIR / f"auto-{session_id}.md"
    try:
        return path, (time.time() if now is None else now) - path.stat().st_mtime
    except OSError:
        return None


def _launching(path: Path) -> bool:
    """Say whether the launcher of this handoff's continuation still runs."""
    want = os.fsencode(path)
    for entry in PROC.glob("[0-9]*/cmdline"):
        try:
            argv = entry.read_bytes().split(b"\0")
        except OSError:
            continue  # it ended meanwhile
        if want in argv and any(arg.endswith(LAUNCHER) for arg in argv):
            return True
    return False


def pending(session_id: str | None, *, now: float | None = None) -> bool:
    """Say whether the cap ended this session and the one that continues it is still on its way."""
    found = _handoff(session_id, now) if session_id else None
    if found is None:
        return False
    path, age = found
    return age < SETTLE or (age < WAIT and _launching(path))


def settled(session_id: str, *, now: float | None = None) -> bool:
    """Say whether the cap ended this session so long ago that its continuation needs nothing more of it."""
    found = _handoff(session_id, now)
    return found is not None and found[1] >= WAIT and not _launching(found[0])


def handoff(session_id: str, *, now: float | None = None) -> Path | None:
    """Return the handoff of a session the cap ended and nothing continued; None if live or `pending`."""
    found = _handoff(session_id, now)
    return None if found is None or pending(session_id, now=now) else found[0]


def prompt(path: Path, text: str | None) -> str:
    """Return the first prompt of the session that continues the capped one, his message under it."""
    head = f"Implement {path}"
    return f"{head}\n\n{text}" if text and text.strip() else head
