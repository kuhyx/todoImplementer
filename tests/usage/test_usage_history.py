"""21b9c44a, kuhy 2026-12-24: a graph of the week's usage limit, with Tuesday's early reset as a drop."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from todoimpl.runner.limitprobe import LimitProbe
from todoimpl.usage import history, oauth
from todoimpl.usage.summary import usage_summary

if TYPE_CHECKING:
    from pathlib import Path

END = 1_798_189_200.0  # Fri 25 Dec 2026, 10:00
TUESDAY = END - 3 * 86400


def _probe(root: Path, used: float, at: float) -> None:
    probe = oauth.Probe(at, None, oauth.Window(used, END))
    LimitProbe(root, fetch=lambda _now: probe, clock=lambda: at).tick()


def test_the_probe_keeps_each_change_and_the_reset_is_a_drop(tmp_path: Path, usage_validator: Any) -> None:
    for i, used in enumerate((0.95, 0.96, 0.96, 0.96, 0.0, 0.0, 0.01)):
        _probe(tmp_path, used, TUESDAY + 300 * i)
    summary = usage_summary(tmp_path, now=TUESDAY + 1900)
    usage_validator.validate(summary)
    rows = summary["week_history"]
    assert [r["used"] for r in rows] == [0.95, 0.96, 0.0, 0.01]
    assert rows[2]["at"] == TUESDAY + 1200


def test_last_week_is_not_shown_and_goes_after_two(tmp_path: Path) -> None:
    old = {"at": END - 20 * 86400, "used": 0.5}
    last = {"at": END - 8 * 86400, "used": 1.0, "estimated": True}
    (tmp_path / history.FILE).write_text(json.dumps([old, last]), encoding="utf-8")
    history.record(tmp_path, oauth.Window(0.1, END), TUESDAY)
    assert history.load(tmp_path) == [last, {"at": TUESDAY, "used": 0.1}]
    assert history.this_week(tmp_path, {"resets_at": END}) == [{"at": TUESDAY, "used": 0.1}]


def test_no_window_or_a_broken_file_is_no_history(tmp_path: Path) -> None:
    assert history.this_week(tmp_path, None) == []
    for text in ("{", "{}"):
        (tmp_path / history.FILE).write_text(text, encoding="utf-8")
        assert history.load(tmp_path) == []
