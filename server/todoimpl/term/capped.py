"""A session the context cap handed off takes no prompt: its message starts the session that continues it.

At his 120k cap `~/.claude/scripts/cc_continue_gate.py` writes `~/.claude/handoff/auto-<session>.md` and
starts `claude "Implement <handoff>"` in place. From then on the gate refuses every prompt typed
into the capped session ("already continuing in a new session"), and Claude Code puts the text back in its
input box.
When the continuation never comes up (0a14297a-0, 2026-12-22: it left no transcript, so `term.json` kept the
capped id), Send resumed the capped session and every message he sent stayed in that box, images too (kuhy:
"i send two images but they never landed ... there is no sign of my request"). A Send to such a session starts
a fresh one on `Implement <handoff>` with his message under it instead.
"""

from __future__ import annotations

import time
from pathlib import Path

HANDOFF_DIR = Path.home() / ".claude" / "handoff"
# Seconds the in-place continuation has to take over (and its SessionStart to rewrite term.json).
SETTLE = 120.0


def handoff(session_id: str, *, now: float | None = None, folder: Path | None = None) -> Path | None:
    """Return the handoff of a session the cap ended at least SETTLE seconds ago; None for a live one."""
    path = (folder or HANDOFF_DIR) / f"auto-{session_id}.md"
    try:
        age = (time.time() if now is None else now) - path.stat().st_mtime
    except OSError:
        return None
    return path if age >= SETTLE else None


def prompt(path: Path, text: str | None) -> str:
    """Return the first prompt of the session that continues the capped one, his message under it."""
    head = f"Implement {path}"
    return f"{head}\n\n{text}" if text and text.strip() else head
