"""A click from a stale board copy (C11, C20, C21): a repeat Start gets the card, refusals name the state."""

from typing import Any

import pytest
from contract_lib import validate
from httpfakes import Live, post
from todoimpl.board.status import Status
from todoimpl.http import refusals


def _drop(live: Live, action: str) -> dict[str, Any]:
    card: dict[str, Any] = live.backend.task_data["card"]
    card["actions"] = [a for a in card["actions"] if a["id"] != action]
    return card


@pytest.mark.parametrize("status", ["queued", "working", "paused_limit"])
def test_start_on_a_card_that_already_started_returns_the_card(live: Live, status: str) -> None:
    _drop(live, "start")["status"] = status
    r = post(live, "start", {})
    assert r.status == 200, r.body
    validate("response", r.json())
    assert r.json()["task"]["status"] == status
    assert live.backend.calls == []


@pytest.mark.parametrize(
    ("status", "message"),
    [
        ("shipping", "start isn't offered: the card is shipping"),
        ("needs_you", "start isn't offered: the card needs you"),
        ("done", "start isn't offered: the card is done"),
    ],
)
def test_start_not_offered_in_other_states_is_refused_naming_the_state(
    live: Live, status: str, message: str
) -> None:
    _drop(live, "start")["status"] = status
    r = post(live, "start", {})
    assert r.status == 409
    assert r.json()["error"] == {"code": "disabled", "message": message}
    assert live.backend.calls == []


@pytest.mark.parametrize("action", ["ship", "spec-ok", "done-manually"])
def test_every_missing_action_names_the_card_state(live: Live, action: str) -> None:
    _drop(live, action)["status"] = "backlog"
    r = post(live, action)
    assert r.json()["error"] == {
        "code": "disabled",
        "message": f"{action} isn't offered: the card is in Backlog",
    }
    assert live.backend.calls == []


@pytest.mark.parametrize("action", ["allow", "deny"])
def test_21b9c44a_a_late_answer_to_a_prompt_says_the_prompt_is_gone(live: Live, action: str) -> None:
    _drop(live, action)["status"] = "working"
    r = post(live, action, {"ask": "0" * 16})
    assert r.status == 409
    assert r.json()["error"] == {
        "code": "disabled",
        "message": f"nothing left to {action}: that prompt is gone, the card is working",
    }
    assert live.backend.calls == []


def test_every_status_has_words() -> None:
    assert set(refusals.STATE_WORDS) == {s.value for s in Status}


@pytest.mark.parametrize("body", [{}, {"answers": {}}, {"answers": {"Q1": ""}}])
def test_spec_answers_without_an_answer_asks_for_one(live: Live, body: dict[str, Any]) -> None:
    r = post(live, "spec-answers", body)
    assert r.status == 400
    assert r.json()["error"] == {"code": "bad_request", "message": "answer at least one question"}
    assert live.backend.calls == []


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"answers": {"Q1": "a"}, "more": 1}, "body must be exactly {answers}"),
        ({"answers": []}, "answers must be an object"),
        ({"answers": {"Q1": "a", "Q2": ""}}, "answers must map Q<n> to non-empty text"),
    ],
)
def test_other_bad_spec_answers_keep_their_reason(live: Live, body: dict[str, Any], message: str) -> None:
    assert post(live, "spec-answers", body).json()["error"]["message"] == message
