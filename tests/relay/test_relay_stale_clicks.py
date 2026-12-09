"""The phone's stale board copy over the relay (C20, C21): same answers as a click on the page."""

from typing import Any

from httpfakes import FakeBackend
from relayfakes import answer, board_handlers, req
from rtdb_relay.tests._fake_rtdb import FakeRtdb
from todoimpl.http.routes import Router


def _start(backend: FakeBackend) -> list[dict[str, Any]]:
    return [req("task_start", {"card": backend.task_id, "args": {}})]


def test_a_repeat_start_answers_the_running_card(
    fake: FakeRtdb, router: Router, backend: FakeBackend
) -> None:
    card = backend.task_data["card"]
    card["actions"] = [a for a in card["actions"] if a["id"] != "start"]
    card["status"] = "working"
    [result] = answer(
        fake, board_handlers(router), [req("task_start", {"card": backend.task_id, "args": {}})]
    )
    assert result["ok"] is True
    assert result["data"]["task"]["status"] == "working"
    assert backend.calls == []


def test_a_missing_action_names_the_card_state(fake: FakeRtdb, router: Router, backend: FakeBackend) -> None:
    card = backend.task_data["card"]
    card["actions"] = []
    card["status"] = "shipping"
    [result] = answer(
        fake, board_handlers(router), [req("task_start", {"card": backend.task_id, "args": {}})]
    )
    assert (result["code"], result["error"]) == ("disabled", "start isn't offered: the card is shipping")


def test_spec_answers_with_an_empty_map_asks_for_an_answer(
    fake: FakeRtdb, router: Router, backend: FakeBackend
) -> None:
    card = backend.task_id
    sent = [req("task_spec_answers", {"card": card, "args": {"answers": {}}})]  # RTDB prunes it to {}
    sent.append(req("task_spec_answers", {"card": card, "args": {}}))
    results = answer(fake, board_handlers(router), sent)
    assert [(r["code"], r["error"]) for r in results] == [("bad_request", "answer at least one question")] * 2
    assert backend.calls == []
