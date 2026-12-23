"""What the fold of a repo's notes (`repotask/automerge.py`) asks of the card's run: may it, and the new part keys.

Both are methods of the Scheduler (`foldable`, `rekey`), as in `stopping.py`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.repotask import legacy
from todoimpl.term import parts as term_parts

if TYPE_CHECKING:
    from .scheduler import Scheduler


def foldable(sched: Scheduler, card: str) -> bool:
    """Say whether the card's notes may be folded into one: no drive or headless turn uses its part keys."""
    with sched._cv:  # noqa: SLF001 - the Scheduler's own lock
        try:
            st = store.load(sched.root / card)
        except StateError:
            return False
        return not sched.busy(card) and (st is None or st.stage not in legacy.ACTIVE)


def rekey(sched: Scheduler, card: str, moved: dict[str, str]) -> None:
    """Give the card's run the new keys of the parts a fold moved (`term/parts.py`)."""
    with sched._cv:  # noqa: SLF001
        if (st := store.load(sched.root / card)) is not None:
            term_parts.rekey(st, sched.root / card, moved)
            sched.save(card, st)
