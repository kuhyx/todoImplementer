"""Needs you says the approve is due, not "the session did not ask", once the ask is on the card (T2656)."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_runner_approval import ALL_TICKED, stub
from todoimpl.runner.files import NeedsYouError
from todoimpl.runner.live import settle

ASK = "A: approve?\n```ask\nchoice c2: Send the mail? | *approve | change\n```\n\nD:"


def test_t2656_asked_after_the_nudge_says_it_waits_for_kuhy(tmp_path: Path) -> None:
    d = stub(tmp_path)
    assert settle(d, ALL_TICKED) == "live_check"  # the one nudge
    d.state.extra["last_reply"] = ASK  # live: 65335b34-0 put c3 in an ask block, then ended on `D:`
    with pytest.raises(NeedsYouError, match="C2 waits for your approve in the board ask") as caught:
        settle(d, ALL_TICKED)
    assert "did not ask" not in str(caught.value)


def test_t2656_no_ask_after_the_nudge_still_says_so(tmp_path: Path) -> None:
    d = stub(tmp_path)
    assert settle(d, ALL_TICKED) == "live_check"
    d.state.extra["last_reply"] = "D: done"
    with pytest.raises(NeedsYouError, match="the session did not ask for it"):
        settle(d, ALL_TICKED)
