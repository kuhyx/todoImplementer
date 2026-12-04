"""A free child the free models failed reruns once on Haiku 5.5 (kuhy, 2026-12-04, T2648).

kuhy: "free child that failed on the free models -> rerun on Haiku 5.5". The mark takes the child off the free
route for good (`chain.free_child`, `chain._free`) and pins its turns to Haiku on the plan or the credits
(`repotask/ticketmodel.mark`). `umbrella/revive.haiku_again` sets it once per child: a second failure stays
`failed` for kuhy, so there is no loop. Pure: no other todoimpl import, so every layer may ask.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from todoimpl.board.state import RunState

KEY: Final = "haiku_rescue"
WHY: Final = "the free models failed this child: it runs again on Haiku 5.5"


def rescued(st: RunState | None) -> bool:
    """Say whether the run was sent back to Haiku after the free models failed it."""
    return st is not None and bool(st.extra.get(KEY))
