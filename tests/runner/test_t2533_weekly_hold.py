"""T2533: an emergency reserve of the weekly plan window (kuhy, 2026-11-27).

At 90 % of `seven_day` medium and low cards start no new plan turn (high ones go on); at 95 % every plan turn
stops at once and pauses until the window resets. The hold has its own mark (`usage-hold.json`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl.repotask import files
from todoimpl.runner import limitprobe
from todoimpl.todo_mcp.items import Item
from todoimpl.usage import hold, oauth

if TYPE_CHECKING:
    from pathlib import Path

NOW = 1_800_000_000.0
RESET = NOW + 43200  # day 7 of the window: the daily allowance is 100 %


LEVELS = [(0.5, "none"), (0.9, "low_medium"), (0.949, "low_medium"), (0.95, "all")]


@pytest.mark.parametrize(("used", "want"), LEVELS)
def test_t2533_levels(tmp_path: Path, used: float, want: str) -> None:
    assert hold.observe(tmp_path, used, RESET, NOW) == want
    assert hold.level(tmp_path, NOW) == want
    assert hold.level(tmp_path, RESET) == "none"  # the window reset lifts it


def _probe(share: float) -> oauth.Probe:
    return oauth.Probe(NOW, None, oauth.Window(share, RESET))


def test_t2533_limit_probe_tick_writes_the_hold(tmp_path: Path) -> None:
    probe = limitprobe.LimitProbe(tmp_path, fetch=lambda _n: _probe(0.96), clock=lambda: NOW)
    probe.tick()
    assert hold.level(tmp_path, NOW) == "all"


def test_t2533_limit_probe_waits_a_minute_from_eighty_five(tmp_path: Path) -> None:
    probe = limitprobe.LimitProbe(tmp_path, fetch=lambda _n: _probe(0.86), clock=lambda: NOW)
    assert probe.wait_after(_probe(0.84)) == limitprobe.INTERVAL
    assert probe.wait_after(None) == limitprobe.INTERVAL
    assert probe.wait_after(_probe(0.86)) == limitprobe.NEAR_INTERVAL == 60.0


def test_t2533_a_single_note_card_keeps_its_note_priority(tmp_path: Path) -> None:
    item = Item("aaaa0009", 0, "t", "b", "kuhyx/x", "todo", None)
    files.snapshot(tmp_path, item, "high")
    assert files.priority(tmp_path) == "high"
    assert not (tmp_path / files.PARTS).exists()  # a section card has no parts to tick
