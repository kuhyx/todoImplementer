"""Efficiency panel: three weekly 0-token ratios, computed live under the filters.

Each carries a caption naming exactly what it measures and its weakness; the
API sends the caption with the number, so the number is never read
without its caveat.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from todoimpl.tokens_api import efficiency_notes, efficiency_weeks
from todoimpl.tokens_api.registry import panel
from .captions import EFFICIENCY_CAPTIONS as CAPTIONS

if TYPE_CHECKING:
    import sqlite3

    from todoimpl.tokens_api.db import Filters


@panel("efficiency", "Efficiency", order=30)
def build(conn: sqlite3.Connection, filters: Filters) -> dict[str, Any]:
    """Return the weekly series under every filter, plus per-note cost, with captions."""
    rows = efficiency_weeks.sessions(conn, filters)
    notes = efficiency_notes.read()
    return {
        "captions": CAPTIONS,
        "filtered_by": ("date range, cwd, model, scope (a session's spend = its matching turns)"),
        "done": efficiency_weeks.done(rows),
        "commits": efficiency_weeks.commits(conn, rows, filters.until),
        "estimate": efficiency_weeks.estimate(conn, rows),
        "notes": notes,
        "notes_weekly": efficiency_notes.weekly(notes, filters.since, filters.until),
    }
