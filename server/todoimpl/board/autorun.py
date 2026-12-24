"""Which terminal cards run on their own (`term/autopilot.py`): the automatic note while it has open boxes.

kuhy, 2026-12-14: the automatic tasks "should work fully automatic ... like a dark software factory:
completely without me interfering with them". A terminal session rests once its turn ends (DOCS-term.md); on
the automatic note that parked 30 open tickets in Finished. So a resting session of the automatic note with
an open box is Working: the overseer types its next step. Only a `kuhy` mark (the one thing no software can
do, said by the overseer) makes it wait on him.

Pure in the note text and the run's `extra`: `board/status.compute` asks it for every card.
"""

from __future__ import annotations

from typing import Any

from todoimpl.umbrella import note

MARKER = "Automatic: all"  # errors/onenote.AUTO.marker (that module imports board.status: no import here)
KEY = "autopilot"  # run.extra: the overseer's record (term/autopilot.py)
RESTS = frozenset({"finished", "needs", "ended"})  # term kinds the overseer moves on; limit and permission wait
SETTLE = 60.0  # a session that writes this long after the overseer stopped its turn is in a new turn


def automatic(body: str) -> bool:
    """Say whether a note is the automatic note: an umbrella whose header has `Automatic: all`."""
    if not note.is_umbrella(body):
        return False
    head = body.split("\n## ", 1)[0]
    return any(line.strip() == MARKER for line in head.split("\n"))


def open_boxes(body: str) -> list[note.Child]:
    """Return the note's children whose box is still open (`- [ ]`)."""
    return [kid for kid in note.children(body) if not kid.done]


def record(extra: dict[str, Any]) -> dict[str, Any]:
    """Return the overseer's record of a run, {} when it has none."""
    found = extra.get(KEY)
    return dict(found) if isinstance(found, dict) else {}


def stopped(extra: dict[str, Any], wrote: float) -> bool:
    """Say whether the overseer stopped the session's turn over the day's cap; `wrote`: when it last wrote."""
    at = float(record(extra).get("halted") or 0.0)
    return at > 0 and wrote <= at + SETTLE


def kuhy(extra: dict[str, Any]) -> str:
    """Return what the overseer said only kuhy can do, "" when nothing waits on him."""
    return str(record(extra).get("kuhy") or "")


def drives(body: str, kind: str, extra: dict[str, Any]) -> bool:
    """Say whether a resting session (`kind`) of this note is the overseer's to move on, not kuhy's to read."""
    return kind in RESTS and automatic(body) and not kuhy(extra) and bool(open_boxes(body))
