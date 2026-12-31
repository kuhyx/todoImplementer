"""1374020a-0: the board says which steps of kuhy's own work are open; the app gives them to his Tasks app."""

from typing import Any

from contract_lib import validate
from todoimpl.board.card import Context, build_card
from todoimpl.board.types import your_steps
from todoimpl.repotask.model import Part
from todoimpl.service.cards import CardTask
from todoimpl.todo_mcp.items import Item

MANUAL = "MANUAL WORK REQUIRED:"
ID = "aaaa1111"


def _item(title: str, body: str, parts: tuple[Part, ...] = ()) -> Item:
    return Item("deadbeef", 0, title, body, "kuhyx/demo", "todo", None, "kuhy", parts=parts)


def _built(item: Item) -> dict[str, Any]:
    task = CardTask("deadbeef-0", item.title, item.body, "kuhyx/demo", "todo", "medium", None, item)
    card = build_card(task, None, Context(live=frozenset(), now=1.0))
    validate("common", card, "task_card")
    return card


def test_the_open_steps_of_kuhys_own_work_are_on_the_board() -> None:
    body = "Why.\n- 10 min: Pick one\n- [ ] 5 min: Pay\n- [x] 5 min: Look\n- 0 min: No\n- 5 min of rest\n"
    steps = "- 10 min: Pick one\n- 5 min: Pay"
    title = f"{MANUAL} buy a disk"
    assert your_steps(title, body) == {"your_steps": steps}
    assert your_steps(title, "Just buy it.") == {}
    assert your_steps("Claude does this", body) == {}
    alone = _built(_item(title, body))
    assert alone["your_steps"] == steps
    parts = tuple(
        Part(f"{ID}-{i}", ID, i, title, body, "medium", None, human=human, held=False, manual=True)
        for i, human in enumerate((True, False))
    )
    card = _built(_item("demo", body, parts))
    assert "your_steps" not in card
    # He answered the asks of the second one: it is Claude's work now.
    assert [part.get("your_steps") for part in card["parts"]] == [steps, None]
