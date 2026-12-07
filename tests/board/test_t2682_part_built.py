"""[T2682] A ticked part showed a check (done) while the run was still in live_check, before Ship deployed it.

kuhy: "for me done means installed and deployed on phone/target device". Card ab42e0a7-0 (diet-guard) showed
all 6 parts checked in live_check with criteria C16-C27 open. A ticked part is now `built` until the run
ships.
"""

from __future__ import annotations

import pytest
from contract_lib import validate
from todoimpl.board.card import Context, build_card
from todoimpl.board.partedit import REASONS
from todoimpl.board.parts import TICKS, parts_of
from todoimpl.board.state import RunState
from todoimpl.repotask.model import Part
from todoimpl.service.cards import CardTask
from todoimpl.todo_mcp.items import Item

KEYS = ("aaaa1111-0", "aaaa1111-1")


def _card() -> CardTask:
    parts = tuple(
        Part(k, k[:8], int(k[-1]), f"t {k}", "Done: b", "medium", None, human=False, held=False) for k in KEYS
    )
    item = Item("ab42e0a7", 0, "diet", "body", "kuhyx/diet-guard", "todo", None, "kuhy", parts=parts)
    return CardTask("ab42e0a7-0", "diet", "body", "kuhyx/diet-guard", "todo", "medium", None, item)


def _run(stage: str) -> RunState:
    return RunState(task_id="ab42e0a7-0", stage=stage, extra={TICKS: {"done": list(KEYS)}})


@pytest.mark.parametrize(
    "stage", ["implement", "live_check", "checks", "gate", "shipping", "failed", "paused_retry"]
)
def test_t2682_a_ticked_part_is_built_until_the_run_ships(stage: str) -> None:
    shown = parts_of(_card(), _run(stage), working=stage in {"implement", "live_check", "checks", "shipping"})
    assert shown is not None
    assert [p["state"] for p in shown] == ["built", "built"]


@pytest.mark.parametrize("stage", ["shipped", "done_manually"])
def test_t2682_a_ticked_part_is_done_once_shipped_or_done_by_kuhy(stage: str) -> None:
    shown = parts_of(_card(), _run(stage), working=False)
    assert shown is not None
    assert [p["state"] for p in shown] == ["done", "done"]


def test_t2682_a_built_part_is_locked_and_the_card_fits_the_contract() -> None:
    card = build_card(_card(), _run("live_check"), Context(live=frozenset({"ab42e0a7-0"}), now=1.0))
    validate("common", card, "task_card")
    assert [p["state"] for p in card["parts"]] == ["built", "built"]
    assert [p["edit"] for p in card["parts"]] == [{"enabled": False, "reason": REASONS["built"]}] * 2
    assert REASONS["built"].startswith("built: not on the device yet")
