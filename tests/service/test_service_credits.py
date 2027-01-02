"""The board's view of the free credits fallback: setting, limit text, route badge, alert, manual work."""

import os
import sys
from datetime import date
from pathlib import Path

import pytest
from contract_lib import validate
from servicefakes import Rig
from todoimpl.apikey import cache
from todoimpl.apikey.keystatus import KeyStatus

KEY = "sk-ant-api03-" + "x" * 30


@pytest.fixture
def ready(rig: Rig, monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> Rig:
    """Credits usable (key, SDK python, cached ok)."""
    Path(os.environ["TODOIMPL_APIKEY"]).write_text(KEY, encoding="utf-8")
    monkeypatch.setenv("TODOIMPL_SDK_PYTHON", sys.executable)
    cache.put(KeyStatus("ok", date(2099, 1, 1), "fine"))
    rig.root.mkdir(parents=True, exist_ok=True)
    return rig


def test_toggle_is_stored_and_shown_by_the_server(ready: Rig) -> None:
    ready.note()
    assert ready.backend.board()["limit"]["credits"]["state"] == "ready"
    off = ready.backend.set_credits_fallback(enabled=False)
    assert off["state"] == "off"
    board = ready.backend.board()
    validate("board", board)
    assert board["limit"]["credits"] == off
    assert ready.backend.set_credits_fallback(enabled=True)["state"] == "ready"


def test_card_route_is_the_latest_turns(ready: Rig) -> None:
    tid = ready.note()
    assert ready.card(tid)["route"] is None
    ready.run(tid, "implement", extra={"route": "credits"})
    assert ready.card(tid)["route"] == "credits"
    validate("board", ready.backend.board())


def test_t1856_a_manual_work_card_is_human_work_with_a_disabled_start(rig: Rig) -> None:
    tid = rig.note(title="MANUAL WORK REQUIRED: rotate Claude API key")
    card = rig.card(tid)
    assert (card["assignee"], card["status"], card["column"]) == ("human", "yours", "backlog")
    (start,) = [a for a in card["actions"] if a["id"] == "start"]
    assert start["enabled"] is False
    assert start["reason"].startswith("MANUAL WORK REQUIRED")
    other = rig.card(rig.note(title="Manual work required: not exact caps"))
    assert other["assignee"] == "claude"
