"""A phone wait never outlives the Pixel: attached means resume, in any stage, with no click (T2080-T2084)."""

from phonefakes import READY
from runnerfakes import Env
from schedfakes import CARD, boot, state
from todoimpl.board import state as store
from todoimpl.board.needs import needs
from todoimpl.board.state import RunState


def stale_spec_wait() -> RunState:
    """Return the state ab42e0a7-0 was stuck in: the spec stage with the phone wait of an old live check."""
    return RunState(
        task_id=CARD, stage="spec_wait", last_tag="A", repo="kuhyx/demo", extra={"waiting_phone": READY}
    )


def test_t2081_a_phone_wait_on_a_spec_card_is_not_a_phone_ask() -> None:
    assert needs(stale_spec_wait()).kind != "phone"


def test_t2081_a_restart_drops_the_stale_phone_wait_of_a_spec_card(world: Env) -> None:
    sched, _ = boot(world)
    try:
        store.save(world.root / CARD, stale_spec_wait())
        sched.after_recover()
        st = state(world)
        assert "waiting_phone" not in st.extra
        assert st.last_tag is None
        assert needs(st).kind == "spec_ok"
    finally:
        sched.close()
