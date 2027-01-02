"""The `free` route: a public card goes on through the free harness while the plan is out (T2531)."""

from types import SimpleNamespace

from schedfakes import CARD
from todoimpl.board.badges import tier_badges
from todoimpl.board.card import current_line
from todoimpl.board.state import RunState
from todoimpl.board.status import Status


def test_t2531_the_card_shows_the_free_badge() -> None:
    run = RunState(task_id=CARD, stage="paused_limit", extra={"route": "free"})
    assert current_line(Status.PAUSED_LIMIT, run, None, 0.0) == "paused by the usage limit"
    assert tier_badges(SimpleNamespace(title="x", body="", parts=()), run)["free"] is True
