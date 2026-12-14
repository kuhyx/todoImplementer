"""T2684: a live check whose only open rows wait for the ship goes on to Ship, never to Needs you.

ab42e0a7-0 (2026-12-07) ended its live check with every row `[x]` but C20/C21 `[~] needs phone: after ship`
and `A: phone: C20/C21 need the ship`; the A parked the card in Needs you and Ship never ran, so nothing
could ever prove C20/C21. kuhy: "it says needs you but it should ship".
"""

from __future__ import annotations

from todoimpl.runner.live import ship_wait

CRITERIA = ["I run a, I see x", "I check the phone, I see 1.2"]
SHIP_ROWS = "- [x] C1: ran a -> saw x\n- [~] C2 [p1]: needs phone: after ship. The Pixel still runs 1.1"


def test_t2684_ship_wait_only_when_nothing_else_is_open() -> None:
    assert ship_wait(SHIP_ROWS, CRITERIA)
    assert not ship_wait("- [x] C1: a\n- [ ] C2: failed", CRITERIA)  # an open row is a real stop
    assert not ship_wait("- [x] C1: a\n- [~] C2: needs phone: the Pixel is not in adb", CRITERIA)
    assert not ship_wait("- [x] C1: a", CRITERIA)  # C2 missing counts as open
    assert not ship_wait("- [x] C1: a\n- [x] C2: b", CRITERIA)  # nothing deferred: the A asks for more
