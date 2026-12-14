"""A phone wait never outlives the Pixel: attached means resume, in any stage, with no click (T2080-T2084)."""

from phonefakes import READY
from schedfakes import CARD
from todoimpl.board.needs import needs
from todoimpl.board.state import RunState


def stale_spec_wait() -> RunState:
    """Return the state ab42e0a7-0 was stuck in: the spec stage with the phone wait of an old live check."""
    return RunState(
        task_id=CARD, stage="spec_wait", last_tag="A", repo="kuhyx/demo", extra={"waiting_phone": READY}
    )


def test_t2081_a_phone_wait_on_a_spec_card_is_not_a_phone_ask() -> None:
    assert needs(stale_spec_wait()).kind != "phone"
