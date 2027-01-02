"""The plan limit as the board's cards see it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.board.types import Credits, Limit
from todoimpl.credits import route
from todoimpl.usage import hold

if TYPE_CHECKING:
    from pathlib import Path


def read(root: Path, now: float) -> Limit:
    """Return the limit, the credits and what the hold leaves, all at `now`."""
    return Limit(
        False,  # noqa: FBT003 - the contract's `active` and `until`: nothing sets a plan limit since cards are terminals
        None,
        Credits(**route.view(root, now)),
        hold.level(root, now),
        hold.used(root, now),
        hold.allowance(root, now),
    )
