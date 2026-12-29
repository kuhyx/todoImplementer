"""A task that the Activity app suggested carries a mark, so the board can show which ones those are."""

from __future__ import annotations

from typing import Any

from contract_lib import validate
from todoimpl.board.card import Context, build_card
from todoimpl.repotask.model import Part
from todoimpl.service.cards import CardTask
from todoimpl.todo_mcp.items import Item

WORDS = "Do it.\n\nkuhy accepted this suggestion from personal-activity-tracker (idea 7)."


def card(body: str, *parts: str) -> dict[str, Any]:
    made = tuple(
        Part(f"aaaa1111-{i}", "aaaa1111", i, f"t{i}", text, "medium", None, human=False, held=False)
        for i, text in enumerate(parts)
    )
    item = Item("deadbeef", 0, "demo", body, "kuhyx/demo", "todo", None, "kuhy", parts=made)
    task = CardTask("deadbeef-0", "demo", body, "kuhyx/demo", "todo", "medium", None, item)
    built = build_card(task, None, Context(live=frozenset(), now=1.0))
    validate("common", built, "task_card")
    return built


def test_the_card_and_the_part_that_came_from_the_activity_app_are_marked() -> None:
    marked = card("body", "his own words", WORDS)
    assert marked["suggested"] is True
    assert [p.get("suggested") for p in marked["parts"]] == [None, True]


def test_a_note_without_parts_is_marked_by_its_body() -> None:
    assert card(WORDS)["suggested"] is True


def test_a_card_of_his_own_has_no_mark() -> None:
    own = card("body", "his own words")
    assert "suggested" not in own
    assert "suggested" not in own["parts"][0]
