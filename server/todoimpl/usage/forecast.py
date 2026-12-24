"""Where the weekly plan limit goes from here: the dashed part of the graph (kuhy, 2026-12-24: "smarter than linear").

Three things make the line. The usual use of each hour of the day (local time, the last three weeks, newer days
count more) gives its shape, so a night is flat. The pace of the last three hours against what those hours usually
use lifts or lowers it, and so does the number of sessions at work against the usual number; both fade within a day.
Time spent near the limit is left out of the usual use: nothing could be spent then.

Tried on the weeks from November to December 2026, mean error in points of the limit after 6 / 12 / 24 h: this
4.6 / 8.3 / 13.5, the week's average as a straight line 6.3 / 9.4 / 15.1, the last 3 h as one 6.8 / 13.7 / 24.7.
"""

from __future__ import annotations

import bisect
import math
import time
from typing import Any

STEP = 1800.0
HOUR = 3600.0
GRID = 600.0
LOOK_BACK = int(21 * 24 * HOUR / STEP)
HALF_LIFE = 7 * 24 * HOUR / STEP
FADE = 24  # steps until the pace of now counts about a third
RECENT = 6  # steps the pace of now is read from
NEAR_FULL = 0.9
SOFT = 0.003  # a share per step, so a quiet hour does not make the pace jump
SPREAD, SPREAD_POWER = 0.046 / 6**0.78, 0.78  # the mean error above, by hours ahead


def _burn(rows: list[dict[str, Any]], now: float) -> list[tuple[float, float, bool]]:
    """Return (start, share used, was near the limit) of each step before `now`, newest first."""
    at, used = [r["at"] for r in rows], [r["used"] for r in rows]
    found = []
    end, high = now, used[-1]
    for _ in range(LOOK_BACK):
        start = end - STEP
        if start < at[0]:
            break
        low = used[bisect.bisect_right(at, start) - 1]
        found.append((start, max(0.0, high - low), low >= NEAR_FULL))  # a reset is a drop, not use
        end, high = start, low
    return found


def _usual(burn: list[tuple[float, float, bool]]) -> list[float]:
    """Return the usual share per step for each hour of the day, smoothed over its neighbours."""
    total, weight = [0.0] * 24, [0.0] * 24
    for age, (start, share, full) in enumerate(burn):
        if not full:
            hour, w = time.localtime(start).tm_hour, 0.5 ** (age / HALF_LIFE)
            total[hour] += w * share
            weight[hour] += w
    mean = sum(total) / max(sum(weight), 1e-9)
    raw = [(t + 2 * mean) / (w + 2) for t, w in zip(total, weight, strict=True)]
    return [(raw[h - 1] + 2 * raw[h] + raw[(h + 1) % 24]) / 4 for h in range(24)]


def _pace(burn: list[tuple[float, float, bool]], usual: list[float], busy: int, typical: float | None) -> float:
    """Return how much faster than usual it goes now (1 = as usual)."""
    last = burn[:RECENT]
    share = sum(s for _, s, _ in last) / len(last)
    expected = sum(usual[time.localtime(at).tm_hour] for at, _, _ in last) / len(last)
    pace = min(4.0, max(0.25, (share + SOFT) / (expected + SOFT)))
    if typical is None:
        return pace
    return math.sqrt(pace * min(3.0, max(0.3, (busy + 1) / (typical + 1))))


def _crossing(points: list[dict[str, float]], key: str) -> float | None:
    """Return when `key` first reaches the limit, None when the week ends before."""
    for a, b in zip(points, points[1:], strict=False):
        if b[key] >= 1 > a[key]:
            return a["at"] + (b["at"] - a["at"]) * (1 - a[key]) / (b[key] - a[key])
    return None


def forecast(
    rows: list[dict[str, Any]], end: float, now: float, busy: int = 0, typical: float | None = None
) -> dict[str, Any] | None:
    """Return the line from `now` to the reset at `end`; None with too little history or a full window.

    `busy` is the number of sessions at work now, `typical` the usual number (None: not known, not counted).
    `points` hold `used` with its likely range `low`..`high`; `hits_at`, `hits_early` and `hits_late` say when each
    of them reaches the limit, None when the reset comes first. The line starts at the last full `GRID` s, so an
    answer asked for again soon is the same one and costs the page nothing.
    """
    if not rows or end <= now or rows[-1]["used"] >= 1:
        return None
    now = max(now - now % GRID, min(now, rows[-1]["at"]))
    burn = _burn(rows, now)
    if len(burn) < 24 * HOUR / STEP:
        return None
    usual = _usual(burn)
    extra = _pace(burn, usual, busy, typical) - 1
    start = level = rows[-1]["used"]
    points = [{"at": now, "used": start, "low": start, "high": start}]
    at, k = now, 0
    while at < end:
        step = min(STEP, end - at)
        level += usual[time.localtime(at).tm_hour] * (1 + extra * math.exp(-k / FADE)) * step / STEP
        at, k = at + step, k + 1
        # twice the mean error held 86 to 90 % of what came; use never goes down
        wide = 2 * SPREAD * ((at - now) / HOUR) ** SPREAD_POWER
        low = max(points[-1]["low"], level - wide)
        points.append({"at": at, "used": level, "low": low, "high": level + wide})
    hits = {f"hits_{name}": _crossing(points, key) for name, key in (("at", "used"), ("early", "high"), ("late", "low"))}
    shown = [{k: round(min(1.0, v), 4) if k != "at" else round(v) for k, v in p.items()} for p in points]
    return {"points": shown, "busy": busy, **hits}
