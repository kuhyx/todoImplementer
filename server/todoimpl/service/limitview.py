"""The plan limit as the board's cards see it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.board.types import Credits, Limit
from todoimpl.credits import route
from todoimpl.usage import hold, limit_state

if TYPE_CHECKING:
    from pathlib import Path


def read(root: Path, now: float) -> Limit:
    """Return the limit, the credits and what the hold leaves, all at `now`."""
    state = limit_state(root)
    active = state.active(now)
    return Limit(
        active,
        state.until if active else None,
        Credits(**route.view(root, now)),
        hold.level(root, now),
        hold.used(root, now),
        hold.allowance(root, now),
    )
