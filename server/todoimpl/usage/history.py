"""How the weekly plan limit moved: one row per change, for the graph behind the board's plan gauge.

The probe (`runner/limitprobe.py`) sees the plan every few minutes but `usage-probe.json` keeps its last
answer only, so an early reset (2026-12-22: 96 % to 0 % with the same end) left no trace. A row holds until
the next one: the graph is a step line. `estimated` marks a row that was worked out, not read.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from todoimpl import atomic

if TYPE_CHECKING:
    from pathlib import Path

    from .oauth import Window

FILE = "usage-history.json"
WEEK = 7 * 86400.0
KEEP = 2 * WEEK  # older rows go at the next write: the graph shows one week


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
    rows = [r for r in rows if r["at"] > now - KEEP]
    atomic.write_text(root / FILE, json.dumps([*rows, {"at": now, "used": week.utilization}]) + "\n")


def this_week(root: Path, week: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Return the rows of the plan week that ends at the window's `resets_at`; none without a window."""
    if week is None:
        return []
    end = week["resets_at"]
    return [r for r in load(root) if end - WEEK <= r["at"] <= end]
