"""Tuesday to Thursday add half a day to the daily allowance (kuhy, 2026-12-07).

A Friday reset gives 4 + 3/2 = 5.5 days; one day is ceil(100 / 5.5) = 19 %, so Monday allows 76 %.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import pytest

from todoimpl.usage import hold

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

RESET = 1796979600.0  # Friday 2026-12-11 10:00 CET, the plan's real seven_day reset
DAY = 86400.0


@pytest.fixture(autouse=True)
def _warsaw(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "Europe/Warsaw")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _on(day: int) -> float:
    """An instant one hour into window day `day` (1..7)."""
    return RESET - 7 * DAY + (day - 1) * DAY + 3600


def test_friday_reset_week_counts_tuesday_to_thursday_half() -> None:
    got = [hold.allowance_at(RESET, _on(d)) for d in range(1, 8)]
    assert got == [0.19, 0.38, 0.57, 0.76, 0.855, 0.95, 1.0]


def test_today_monday_lifts_a_hold_at_58_percent(tmp_path: Path) -> None:
    monday = 1796661074.0  # 2026-12-07 17:31 CET: 58 % used, which N/7 (57 %) held
    hold.observe(tmp_path, 0.58, RESET, monday)
    assert hold.allowance(tmp_path, monday) == 0.76
    assert hold.level(tmp_path, monday) == hold.NONE
    hold.observe(tmp_path, 0.77, RESET, monday)
    assert hold.level(tmp_path, monday) == hold.ALLOWANCE
    assert hold.until(tmp_path, monday) == RESET - 3 * DAY  # Tuesday 10:00 adds the next half day


@pytest.mark.parametrize("shift", range(7))
def test_any_reset_weekday_ends_the_week_at_100_and_never_drops(shift: int) -> None:
    reset = RESET + shift * DAY
    got = [hold.allowance_at(reset, _on(d) + shift * DAY) for d in range(1, 8)]
    assert got == sorted(got)
    assert got[-1] == 1.0
