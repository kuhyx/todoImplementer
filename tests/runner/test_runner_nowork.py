"""A run the free models failed (card 3f9de200-0) never goes free again."""

from __future__ import annotations

from todoimpl.board.state import RunState
from todoimpl.runner import chain, nowork


def test_an_off_free_run_never_counts_as_a_free_child() -> None:
    st = RunState("x-0", "implement", repo="kuhyx/wake-alarm", note_body="Tier: free")
    st.extra[nowork.KEY] = True
    assert not chain.free_child(st)
