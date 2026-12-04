"""A free child the free models failed reruns once on Haiku 5.5 (kuhy, 2026-12-04, T2648).

kuhy: "free child that failed on the free models -> rerun on Haiku 5.5". The mark takes the child off the free
route for good (`chain.free_child`, `chain._free`) and pins its turns to Haiku on the plan or the credits
(`repotask/ticketmodel.mark`). `umbrella/revive.haiku_again` sets it once per child; past that, `sonnet_again`
gives a Haiku ticket one more Haiku try, then one on Sonnet (T2651); a Sonnet failure stays `failed` for kuhy,
so there is no loop. Pure: no other todoimpl import, so every layer may ask.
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


# T2651 (kuhy, 2026-12-04): an automatic ticket Haiku failed gets one more Haiku try, then one on Sonnet,
# before kuhy is asked. `umbrella/revive.sonnet_again` counts the failures; `repotask/ticketmodel.mark` pins.
FAILS: Final = "haiku_fails"  # failures of Haiku's own work on this ticket
SONNET_KEY: Final = "sonnet_rescue"
SONNET: Final = "claude-sonnet-5-5"
HAIKU: Final = "claude-haiku-5-5"  # = ticketmodel.HAIKU; revive cannot import ticketmodel (a cycle)
TICKET_KEY: Final = "ticket_model"  # = ticketmodel.KEY
TRIES: Final = 2  # Haiku failures before Sonnet takes it
SONNET_WHY: Final = "Haiku 5.5 failed this ticket twice: it runs again on Sonnet 5.5"
AGAIN_WHY: Final = "Haiku 5.5 failed this ticket once: it runs again on Haiku with a fresh budget"


def escalated(st: RunState | None) -> bool:
    """Say whether the run was sent to Sonnet after Haiku failed it twice."""
    return st is not None and bool(st.extra.get(SONNET_KEY))
