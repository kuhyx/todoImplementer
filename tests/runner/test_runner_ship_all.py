"""Every card ships itself at the gate, a closing run closes itself, a restart finishes both (T2060)."""

from __future__ import annotations

import pytest
from schedfakes import CARD
from todoimpl.board.state import RunState
from todoimpl.runner.restart import restart_stage
from todoimpl.todo_mcp.items import Item

PLAIN = {"body": "done: hello.txt exists"}  # no done_check, no auto-ship tick


@pytest.fixture
def ships(monkeypatch: pytest.MonkeyPatch) -> None:
    """Apply the production rule: nothing rests at the gate (the suite holds it by default, see conftest)."""
    monkeypatch.delenv("TODOIMPL_HOLD_GATE")


def test_t2060_a_failed_ship_retries_into_shipping_not_the_gate(ships: None) -> None:
    st = RunState(task_id=CARD, stage="failed", started_at=1.0)
    st.extra["failed_stage"], st.error = "shipping", "red after the rebase"
    item = Item("abcd1234", 0, "t", PLAIN["body"], "demo", "todo", None)
    assert restart_stage(st, item) == "shipping"
