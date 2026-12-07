"""T2684: a live check whose only open rows wait for the ship goes on to Ship, never to Needs you.

ab42e0a7-0 (2026-12-07) ended its live check with every row `[x]` but C20/C21 `[~] needs phone: after ship`
and `A: phone: C20/C21 need the ship`; the A parked the card in Needs you and Ship never ran, so nothing
could ever prove C20/C21. kuhy: "it says needs you but it should ship".
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from schedfakes import CARD, IMPL, boot, reply, state, wait_stage
from todoimpl.board import state as store
from todoimpl.runner.live import ship_wait
from todoimpl.runner.scheduler import Scheduler

if TYPE_CHECKING:
    from runnerfakes import Env

PLAN2 = reply("## Acceptance criteria\nC1. I run a, I see x\nC2. I check the phone, I see 1.2\n\nD: planned")
CRITERIA = ["I run a, I see x", "I check the phone, I see 1.2"]
SHIP_ROWS = "- [x] C1: ran a -> saw x\n- [~] C2 [p1]: needs phone: after ship. The Pixel still runs 1.1"
SHIP_ASK = reply(f"{SHIP_ROWS}\n\nA: phone: C2 needs the ship, then the Pixel shows 1.2")


def test_t2684_ship_wait_only_when_nothing_else_is_open() -> None:
    assert ship_wait(SHIP_ROWS, CRITERIA)
    assert not ship_wait("- [x] C1: a\n- [ ] C2: failed", CRITERIA)  # an open row is a real stop
    assert not ship_wait("- [x] C1: a\n- [~] C2: needs phone: the Pixel is not in adb", CRITERIA)
    assert not ship_wait("- [x] C1: a", CRITERIA)  # C2 missing counts as open
    assert not ship_wait("- [x] C1: a\n- [x] C2: b", CRITERIA)  # nothing deferred: the A asks for more


def test_t2684_after_ship_ask_goes_on_to_ship(world: Env) -> None:
    sched, _ = boot(world, PLAN2, IMPL, SHIP_ASK, done_check="true")
    try:
        sched.start(CARD)
        st = wait_stage(world, sched, "gate")
        assert st.last_tag is None
        assert "waiting_phone" not in st.extra
        assert st.extra["partial"] == {"done": ["C1"], "open": [], "deferred": ["C2"]}
    finally:
        sched.close()


def test_t2684_a_card_parked_on_the_ship_is_settled_on_restart(world: Env) -> None:
    sched, client = boot(world, PLAN2, IMPL, SHIP_ASK, done_check="true")
    sched.start(CARD)
    wait_stage(world, sched, "gate")
    sched.close()
    st = state(world)  # rewrite it as the pre-T2684 rule left it: parked in Needs you on the A
    st.stage, st.last_tag, st.live_check = "live_check", "A", None
    st.extra.pop("partial", None)
    st.extra["waiting_phone"] = {"note": "C2 needs the ship", "tried_attached": True}
    store.save(world.root / CARD, st)
    (world.root / CARD / "live_check.md").write_text(SHIP_ROWS, encoding="utf-8")
    turns = len(world.calls())
    again = Scheduler(client, world.root, check_timeout=20)
    try:
        st = wait_stage(world, again, "gate")
        assert st.extra["partial"] == {"done": ["C1"], "open": [], "deferred": ["C2"]}
        assert len(world.calls()) == turns  # settled from the stored checklist, no turn spent
    finally:
        again.close()
