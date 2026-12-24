"""How the weekly plan limit moved: one row per change, for the graph behind the board's plan gauge.

The probe (`runner/limitprobe.py`) sees the plan every few minutes but `usage-probe.json` keeps its last
answer only, so an early reset (2026-12-22: 96 % to 0 % with the same end) left no trace. A row holds until
the next one: the graph is a step line. `estimated` marks a row that was worked out, not read.
"""

from __future__ import annotations

import json
import math
from typing import TYPE_CHECKING, Any

from todoimpl import atomic

if TYPE_CHECKING:
    from pathlib import Path

    from .oauth import Window

FILE = "usage-history.json"
WEEK = 7 * 86400.0
BUSY_FILE = "usage-busy.json"  # the usual number of sessions at work, for the forecast
DAY = 86400.0


def load(root: Path) -> list[dict[str, Any]]:
    """Return the stored rows, oldest first; a missing or broken file is an empty history."""
    try:
        rows = json.loads((root / FILE).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return []
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def record(root: Path, week: Window, now: float) -> None:
    """Add the weekly window's use at `now` unless it is what the last row says."""
    rows = load(root)
    if rows and rows[-1].get("used") == week.utilization:
        return
    atomic.write_text(root / FILE, json.dumps([*rows, {"at": now, "used": week.utilization}]) + "\n")


def note_busy(root: Path, busy: int, now: float) -> None:
    """Fold the number of sessions at work into its running average (the last week counts most)."""
    old = _busy(root)
    if old is None:
        new = {"since": now, "at": now, "mean": float(busy)}
    else:
        keep = math.exp(-max(0.0, now - old["at"]) / WEEK)
        new = {"since": old["since"], "at": now, "mean": old["mean"] * keep + busy * (1 - keep)}
    atomic.write_text(root / BUSY_FILE, json.dumps(new) + "\n")


def _busy(root: Path) -> dict[str, float] | None:
    try:
        data = json.loads((root / BUSY_FILE).read_text(encoding="utf-8"))
        return {k: float(data[k]) for k in ("since", "at", "mean")}
    except OSError, ValueError, KeyError, TypeError:
        return None


def typical_busy(root: Path) -> float | None:
    """Return the usual number of sessions at work; None until a whole day was counted."""
    data = _busy(root)
    return data["mean"] if data is not None and data["at"] - data["since"] >= DAY else None


def every_week(root: Path) -> dict[str, Any]:
    """Return all rows in columns: minutes since the row before, percent of the limit, and which are estimated.

    A third of the size of the rows themselves: the phone reads this over the relay when the sheet opens.
    """
    rows = load(root)
    minutes = [round(r["at"] / 60) for r in rows]
    percent = [round(r["used"] * 100, 1) for r in rows]
    percent = [int(p) if p == int(p) else p for p in percent]
    return {
        "minutes": minutes[:1] + [b - a for a, b in zip(minutes, minutes[1:], strict=False)],
        "percent": percent,
        "estimated": [int(bool(r.get("estimated"))) for r in rows],
    }


def this_week(root: Path, week: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Return the rows of the plan week that ends at the window's `resets_at`; none without a window."""
    if week is None:
        return []
    end = week["resets_at"]
    return [r for r in load(root) if end - WEEK <= r["at"] <= end]
