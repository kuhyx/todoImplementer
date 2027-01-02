"""When a card last did something real (T2402, T2404)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from todoimpl.board.lastactivity import EVENTS, card_activity, last_activity

if TYPE_CHECKING:
    from pathlib import Path


def test_t2402_last_activity_skips_what_is_not_a_timed_session_event(tmp_path: Path) -> None:
    events = tmp_path / EVENTS
    assert last_activity(events) is None  # no file
    rows = [
        {"type": "activity", "at": 5.0, "kind": "user"},
        {"type": "activity", "at": True, "kind": "user"},
        {"type": "activity", "kind": "text"},
        {"type": "tool", "at": 9.0},
        [1, 2],
    ]
    events.write_text("\n".join(json.dumps(r) for r in rows) + "\n{half", "utf-8")
    assert last_activity(events) == 5.0
    events.write_text(json.dumps({"type": "activity", "at": 7.0, "kind": "system"}) + "\n", "utf-8")
    assert last_activity(events) is None  # only board lines: no real activity
    events.write_text(json.dumps({"type": "activity", "at": 3.0, "kind": "user"}) + "\n" + "x" * 100, "utf-8")
    assert last_activity(events, tail=50) is None  # the tail window holds no whole activity line
    assert last_activity(events) == 3.0


def test_t2404_card_activity_reads_the_events_of_the_card(tmp_path: Path) -> None:
    (tmp_path / "587cf325-0").mkdir()
    row = {"type": "activity", "at": 123.0, "kind": "user"}
    (tmp_path / "587cf325-0" / EVENTS).write_text(json.dumps(row) + "\n", "utf-8")
    assert card_activity(tmp_path, "587cf325-0") == 123.0
    assert card_activity(tmp_path, "00000000-0") is None
