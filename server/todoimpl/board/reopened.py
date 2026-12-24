"""Which Done card takes a message: one whose terminal session can resume (kuhy, 2026-12-24, 21b9c44a-0).

"I would like to be able to sned a new prompt to already finsihed session": Done ends the card's session, but
Claude Code keeps its transcript and `--resume` finds it from any folder. `runner/reopen.py` opens the card.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from .status import MANUAL_STAGE, TERM

if TYPE_CHECKING:
    from .state import RunState


def can(run: RunState) -> bool:
    """Say whether a message can resume the resting card's session: its transcript is still on disk."""
    term = run.extra.get(TERM)
    if run.stage != MANUAL_STAGE or not isinstance(term, dict) or not term.get("session_id"):
        return False
    path = term.get("transcript")
    return isinstance(path, str) and Path(path).is_file()
