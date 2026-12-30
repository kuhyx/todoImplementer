"""A Done card is named after the work that was done, not its repo (ec42c854-0)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl.board.state import RunState
from todoimpl.errors import onenote
from todoimpl.runner.files import write_json
from todoimpl.service import donetitle
from todoimpl.service.cards import CardTask
from todoimpl.todo_mcp.items import Item

if TYPE_CHECKING:
    from pathlib import Path

REPO = "kuhyx/demo"


def _run(stage: str = "shipped", **extra: object) -> RunState:
    return RunState(task_id="x", stage=stage, repo=REPO, extra={"repotask_title": "demo", **extra})


def _parts(directory: Path, *titles: str, done: tuple[int, ...] = (), held: tuple[int, ...] = ()) -> None:
    rows = [{"key": str(i), "title": t, "human": False, "held": i in held} for i, t in enumerate(titles)]
    write_json(directory / "parts.json", rows)
    write_json(directory / "parts-done.json", {"done": [str(i) for i in done]})


def test_the_first_task_and_the_number_of_the_others() -> None:
    assert donetitle.line([]) == ""
    assert donetitle.line(["Fix  the login "]) == "Fix the login"
    assert donetitle.line(["Fix the login", "b", " ", "c"]) == "Fix the login +2 more"
    long = "Fix the login " * 10
    assert donetitle.line([long]) == long.strip()  # alone it is as long as any card's title
    cut = donetitle.line([long, "b"])
    assert cut.endswith("… +1 more")
    assert len(cut) < 85


def test_a_shipped_card_names_the_ticked_parts(tmp_path: Path) -> None:
    _parts(tmp_path, "first", "second", "third", done=(1, 2))
    assert donetitle.of_run(tmp_path, _run(), REPO) == "second +1 more"
    _parts(tmp_path, "other", "second")  # no tick kept: every part of the drive
    assert donetitle.of_run(tmp_path, _run(), REPO) == "other +1 more"


def test_a_card_done_by_hand_names_what_the_click_closed(tmp_path: Path) -> None:
    _parts(tmp_path, "held one", "old cycle", held=(0,))
    assert donetitle.of_run(tmp_path, _run("done_manually"), REPO) == "old cycle"  # closed before it was kept
    assert donetitle.of_run(tmp_path, _run("done_manually", done_tasks=["new"]), REPO) == "new"


def test_a_card_with_its_own_title_or_no_tasks_or_open_again_keeps_its_name(tmp_path: Path) -> None:
    assert donetitle.of_run(tmp_path, _run(), REPO) == "demo"
    _parts(tmp_path, "first")
    assert donetitle.of_run(tmp_path, _run(repotask_title="MANUAL: pay"), REPO) == "MANUAL: pay"
    assert donetitle.of_run(tmp_path, _run(reopened=True), REPO) == "demo"


@pytest.mark.parametrize("kind", [*onenote.KINDS, *onenote.LEGACY])
def test_an_automatic_note_is_named_after_its_done_tickets(kind: onenote.Kind) -> None:
    rows = [("-", "aaaaaaaa", "Dropped"), ("x", "bbbbbbbb", "Fix kartka: slow [971debc8]"), ("x", "cccccccc", "C")]
    head = ["Umbrella: per-repo", kind.marker, *(f"- [{m}] kuhyx/kartka ({k})" for m, k, _ in rows)]
    body = "\n".join([*head, *(f"## kuhyx/kartka ({k})\n{t}\n\nmore" for _, k, t in rows)])
    item = Item("12345678", 0, kind.title, body, None, "done", None)
    card = CardTask("12345678-0", kind.title, body, None, "done", "low", None, item)
    named = donetitle.of_note(card)
    assert (named.title, named.item.title) == ("Fix kartka: slow +1 more", kind.title)
    plain = CardTask("12345678-0", "mine", "no umbrella", None, "done", "low", None, item)
    assert donetitle.of_note(plain) is plain
