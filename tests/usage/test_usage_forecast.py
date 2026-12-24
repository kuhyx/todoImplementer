"""kuhy, 2026-12-24: the graph shows where the weekly limit is most likely hit, "smarter than just linear"."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from todoimpl.usage import history
from todoimpl.usage.forecast import forecast

if TYPE_CHECKING:
    from pathlib import Path

HOUR = 3600.0
DAY = 24 * HOUR
NOON = time.mktime((2026, 12, 21, 12, 0, 0, 0, 0, -1))


def _days(share: float, now: float = NOON) -> list[dict[str, float]]:
    """Five days that use `share` an hour from 09:00 to 17:00 and nothing at night."""
    rows, used = [{"at": now - 5 * DAY, "used": 0.0}], 0.0
    for k in range(1, 5 * 24 + 1):
        at = now - 5 * DAY + k * HOUR
        if 9 < time.localtime(at).tm_hour <= 17:
            used += share
            rows.append({"at": at, "used": round(used, 4)})
    return rows


def _at(found: dict, at: float) -> float:
    return min(found["points"], key=lambda p: abs(p["at"] - at))["used"]


def test_a_night_is_flat_and_a_day_is_steep() -> None:
    found = forecast(_days(0.01), NOON + 2 * DAY, NOON)
    assert found is not None
    night = _at(found, NOON + 17 * HOUR) - _at(found, NOON + 11 * HOUR)
    day = _at(found, NOON + 28 * HOUR) - _at(found, NOON + 22 * HOUR)
    assert day > 4 * night


def test_more_sessions_than_usual_hit_the_limit_sooner() -> None:
    rows = _days(0.02)
    calm = forecast(rows, NOON + 3 * DAY, NOON, busy=1, typical=3.0)
    rush = forecast(rows, NOON + 3 * DAY, NOON, busy=9, typical=3.0)
    assert calm and rush and calm["hits_at"] and rush["hits_at"]
    assert rush["hits_at"] < calm["hits_at"]
    assert rush["hits_early"] < rush["hits_at"]


def test_a_reset_before_the_limit_is_no_hit_and_a_full_window_has_no_line() -> None:
    found = forecast(_days(0.002), NOON + 6 * HOUR, NOON)
    assert found is not None and found["hits_at"] is None
    assert found["points"][-1]["at"] == NOON + 6 * HOUR
    assert forecast([*_days(0.01), {"at": NOON, "used": 1.0}], NOON + DAY, NOON) is None
    assert forecast([{"at": NOON - HOUR, "used": 0.1}], NOON + DAY, NOON) is None


def test_the_usual_number_of_sessions_needs_a_day(tmp_path: Path) -> None:
    history.note_busy(tmp_path, 4, NOON)
    assert history.typical_busy(tmp_path) is None
    history.note_busy(tmp_path, 4, NOON + DAY)
    assert history.typical_busy(tmp_path) == 4


def test_an_answer_asked_for_again_soon_is_the_same_one() -> None:
    rows = _days(0.01)
    assert forecast(rows, NOON + 2 * DAY, NOON + 1) == forecast(rows, NOON + 2 * DAY, NOON + 500)
    assert forecast(rows, NOON + 2 * DAY, NOON + 1) != forecast(rows, NOON + 2 * DAY, NOON + 700)
