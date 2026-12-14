"""Cutover at server start: an open card the pipeline left resting on him moves to its terminal session."""

from __future__ import annotations

from typing import TYPE_CHECKING

from runnerfakes import Notes
from todoimpl.board import state as store
from todoimpl.runner import recovery
from todoimpl.term import driver as term_driver

if TYPE_CHECKING:
    from pathlib import Path

SID = "fda29ac5-ca44-489b-ae0a-6ea313692299"


def test_a_restart_moves_an_open_card_resting_on_him(tmp_path: Path) -> None:
    st = store.RunState("abcd1234-1", "implement", session_id=SID, last_tag="A", repo="kuhyx/demo")
    store.save(tmp_path / "abcd1234-1", st)
    assert recovery.interrupted(tmp_path, Notes()) == []  # no term.on: the pipeline keeps it resting
    (tmp_path / term_driver.SWITCH).write_text("", encoding="utf-8")
    assert recovery.interrupted(tmp_path, Notes()) == ["abcd1234-1"]


def test_a_card_that_never_ran_a_session_is_not_moved(tmp_path: Path) -> None:
    st = store.RunState("abcd1234-1", "implement", last_tag="A", repo="kuhyx/demo")
    store.save(tmp_path / "abcd1234-1", st)
    (tmp_path / term_driver.SWITCH).write_text("", encoding="utf-8")
    assert recovery.interrupted(tmp_path, Notes()) == []
