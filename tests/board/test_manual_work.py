"""1374020a-0: the lock on kuhy's PC counts the board's open manual work, as his phone does.

The cases are those of ``app/test/sync/given_tasks_test.dart``: change both together.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
from contract_lib import validate
from manual_work import MANUAL, main, manual_work
from todoimpl.board.card import Context, build_card
from todoimpl.board.types import your_steps
from todoimpl.repotask.model import Part
from todoimpl.service.cards import CardTask
from todoimpl.todo_mcp.items import Item


def _card(ident: str, title: str, column: str = "running", **states: str) -> dict[str, Any]:
    card = {"id": ident, "title": title, "column": column, "repo": "kuhyx/demo"}
    parts = [{"id": f"{ident}-{i}", "title": t, "state": s} for i, (t, s) in enumerate(states.items())]
    return card | ({"parts": parts} if parts else {})


ID = "aaaa1111"


def _item(title: str, body: str, parts: tuple[Part, ...] = ()) -> Item:
    return Item("deadbeef", 0, title, body, "kuhyx/demo", "todo", None, "kuhy", parts=parts)


def _built(item: Item) -> dict[str, Any]:
    task = CardTask("deadbeef-0", item.title, item.body, "kuhyx/demo", "todo", "medium", None, item)
    card = build_card(task, None, Context(live=frozenset(), now=1.0))
    validate("common", card, "task_card")
    return card


BOARD = {
    "tasks": [
        _card("a", "A", **{"Build it": "todo", f"{MANUAL} plug the cable in": "human", "Ship it": "done"}),
        _card("b", "B", "done", **{f"{MANUAL} was done": "human"}),
        _card("c", f"{MANUAL}  buy a disk", "needs_you"),
        _card("d", f"{MANUAL} bought", "done"),
        _card("e", "Claude does this"),
    ]
}


def test_steps_of_a_task_are_lines_of_its_notes() -> None:
    card = _card("c", f"{MANUAL} buy a disk") | {"your_steps": "- 10 min: Pick one\n- 5 min: Pay"}
    part = _card("a", "A", **{f"{MANUAL} plug it in": "human"})
    part["parts"][0]["your_steps"] = "- 15 min: Open the case"
    assert [row["notes"] for row in manual_work({"tasks": [card, part]})] == [
        "kuhyx/demo\n- 10 min: Pick one\n- 5 min: Pay",
        "kuhyx/demo\n- 15 min: Open the case",
    ]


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


def test_only_the_open_manual_work_is_given_by_its_own_id() -> None:
    assert manual_work(BOARD, "http://b") == [
        {"id": "a-1", "title": "plug the cable in", "notes": "kuhyx/demo", "url": "http://b/#task=a"},
        {"id": "c", "title": "buy a disk", "notes": "kuhyx/demo", "url": "http://b/#task=c"},
    ]


@pytest.mark.parametrize(
    ("body", "code"), [(json.dumps(BOARD), 0), ('{"tasks": []}', 0), ("{}", 1), ("<html>", 1)]
)
def test_a_board_without_a_list_is_an_error_and_never_an_empty_list(
    body: str, code: int, capsys: pytest.CaptureFixture[str]
) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *_: object) -> None:
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.handle_request, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"
        assert main(base) == code
    out = capsys.readouterr()
    if code:
        assert out.out == ""
        assert "gave no list" in out.err
    else:
        assert json.loads(out.out) == manual_work(json.loads(body), base)


def test_a_board_that_is_down_is_an_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main("http://127.0.0.1:1") == 1
    assert capsys.readouterr().out == ""
