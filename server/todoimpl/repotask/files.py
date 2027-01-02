"""The repo task's two files in its run dir.

`parts.json` is written only by the server (the parts of this drive, in work order). `parts-done.json` tells
which part is finished and the steps a part was split into; no program writes it now, and the board overlays
it onto the first.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from todoimpl.board.parts import TICKS
from todoimpl.errors.marks import free_ok
from todoimpl.runner import buildqueue
from todoimpl.runner.files import read_json, write_json

from . import lane

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState
    from todoimpl.todo_mcp.items import Item

    from .model import Part

PARTS = "parts.json"
DONE = "parts-done.json"


@dataclass(frozen=True)
class Ticks:
    """What Claude recorded: finished part keys and, per part, the steps it was split into."""

    done: tuple[str, ...] = ()
    steps: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    no_code: dict[str, str] = field(default_factory=dict)  # part key -> why it was done with no code change

    def progress(self, key: str) -> dict[str, int] | None:
        """Return `{done, total}` of a part's steps, None when it was not split."""
        found = self.steps.get(key)
        if not found:
            return None
        return {"done": sum(1 for step in found if step["done"]), "total": len(found)}


PRIORITIES = ("low", "medium", "high")
OWN = "own.json"  # {"own": true} when kuhy made the card's note: no board hold stops it, only the plan limit
PRIORITY = "priority.json"  # the card's priority for the weekly reserve (T2533)


def _top(found: list[Any]) -> str:
    known = [PRIORITIES.index(p) for p in found if p in PRIORITIES]
    return PRIORITIES[max(known)] if known else "medium"


def snapshot(run_dir: Path, item: Item, note_priority: str = "medium") -> None:
    """Write the drive's parts in work order (the tick command checks their keys), priority and lane.

    The priority is the highest of the card's note and its parts' parent notes (T2533); a card of only other
    apps' reports is low. The lane orders queued runs: kuhy's before automatic ones (T2580).
    """
    if item.parts:
        rows = [{"key": p.key, "title": p.title, "human": p.human, "held": p.held} for p in item.parts]
        write_json(run_dir / PARTS, rows)
    first = lane.first(item.parts, item.body)
    own = note_priority if item.parts else lane.priority(note_priority, item.body)
    level = _top([own, *(p.priority for p in item.parts)])
    # a no-limit red may go free (T2623); any other app-error ticket keeps the run off free models (T2445)
    fix = any(not free_ok(text) for text in (item.body, *(p.body for p in item.parts if p.actionable)))
    write_json(run_dir / PRIORITY, {"priority": level, "lane": first, "error_fix": fix})
    buildqueue.write_level(run_dir, level)  # the build queue's order (T2683)
    mark_own(run_dir, item)


def is_own(item: Item) -> bool:
    """Say whether kuhy asked for the card: his note, or a lane `kuhy` one (no automatic ticket line in it).

    Live (2026-12-14): "Merge similar tasks" rewrote kuhy's notes into notes `created_by` claude, so
    7ea3770e-0 (an umbrella of two) and a5f05d17-0 (a part of the merged book-guard note) still waited on
    the daily allowance. The lane already reads who asked: an `Error-Signature:` or `Reset-Key:` line marks
    Claude's automatic tickets (`repotask/lane.py`).
    """
    return item.created_by != "claude" or lane.first(item.parts, item.body) == lane.KUHY


def mark_own(run_dir: Path, item: Item) -> None:
    """Record whether kuhy asked for the card (`is_own`): only the plan limit holds it then."""
    if run_dir.is_dir():
        write_json(run_dir / OWN, {"own": is_own(item)})


def own(run_dir: Path) -> bool:
    """Say whether kuhy made the card: like his terminal, only the real plan limit holds it (kuhy 2026-12-14)."""
    data = read_json(run_dir / OWN)
    return isinstance(data, dict) and data.get("own") is True


def set_level(run_dir: Path, level: str) -> None:
    """Store the priority kuhy picked (T2683): the weekly reserve and the build queue see it before a drive.

    The next drive's snapshot writes it again from the notes; an umbrella's children take it too.
    """
    data = read_json(run_dir / PRIORITY)
    if isinstance(data, dict):
        write_json(run_dir / PRIORITY, {**data, "priority": level})
    if run_dir.is_dir():
        buildqueue.write_level(run_dir, level)
    children = run_dir / buildqueue.CHILDREN
    for child in sorted(children.iterdir()) if children.is_dir() else ():
        buildqueue.write_level(child, level)


def priority(run_dir: Path) -> str:
    """Return the card's priority as the last drive wrote it; `medium` when unknown."""
    try:
        data = json.loads((run_dir / PRIORITY).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return "medium"
    return _top([data.get("priority")] if isinstance(data, dict) else [])


def lane_rank(run_dir: Path) -> int:
    """Return the queue rank of a run's lane as the last snapshot wrote it; kuhy's (0) when unknown."""
    data = read_json(run_dir / PRIORITY)
    found = data.get("lane") if isinstance(data, dict) else None
    return lane.rank(found) if found in lane.ORDER else 0


def queue_order(root: Path, cards: list[str]) -> list[str]:
    """Return queued cards kuhy's first, then the board's, then other apps' reports; FIFO inside a lane."""
    return sorted(cards, key=lambda card: lane_rank(root / card))


def known(run_dir: Path) -> set[str]:
    """Return the keys of the parts the run may tick (actionable ones of the latest snapshot)."""
    rows = read_json(run_dir / PARTS) or []
    return {str(row["key"]) for row in rows if not (row["human"] or row["held"])}


def read(run_dir: Path) -> Ticks:
    """Return the ticks Claude recorded; none when the file is missing or unreadable."""
    data = read_json(run_dir / DONE)
    if not isinstance(data, dict):
        return Ticks()
    return Ticks(tuple(data.get("done", [])), dict(data.get("steps", {})), dict(data.get("no_code", {})))


def reset(run_dir: Path) -> None:
    """Forget the ticks: a new cycle starts with every part open."""
    (run_dir / DONE).unlink(missing_ok=True)


def ticked(run_dir: Path, item: Item) -> list[Part]:
    """Return the item's parts Claude has ticked, in work order."""
    done = set(read(run_dir).done)
    return [part for part in item.parts if part.actionable and part.key in done]


def overlay(run_dir: Path, run: RunState) -> RunState:
    """Return the repo task's run with the ticks attached for the card (not saved); other runs unchanged."""
    if not run.extra.get("repotask"):
        return run
    ticks = read(run_dir)
    progress = {key: found for key in ticks.steps if (found := ticks.progress(key))}
    return replace(run, extra={**run.extra, TICKS: {"done": list(ticks.done), "progress": progress}})
