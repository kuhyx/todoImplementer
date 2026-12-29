"""The parts of a repo task as its card shows them: one server-computed state per part."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from .types import is_manual, your_steps

if TYPE_CHECKING:
    from todoimpl.repotask.model import Part

    from .state import RunState
    from .types import TaskLike

_NEEDS = re.compile(r"(?m)^\s*Needs:\s*(.+?)\s*$")
NO_ASK = "yours: the note has no Needs: line saying what"
TICKS = "parts_ticks"  # overlay of the run dir's parts-done.json: {"done": [...], "progress": {key: {...}}}
# A ticked part is done only once it is on the device (kuhy, 2026-12-07, T2682: "done means installed and
# deployed"). `shipped` is the one stage Ship sets after its push and the repo's deploy both went green
# (runner/shipstage.py: a refused push or a red deploy returns `implement` or fails, never `shipped`;
# DOCS-landing.md). `done_manually` is kuhy's own word that it is done. Every earlier stage
# (live_check, checks, gate, shipping, a failed or paused run) has only built the part. A new cycle clears
# the ticks, so a part ticked in cycle N+1 is built again until that cycle ships.
DEPLOYED = ("shipped", "done_manually")
# What `~/src/personal-activity-tracker/pat/answers.py` writes under a task that kuhy started from its suggestions.
SUGGESTED = "accepted this suggestion from personal-activity-tracker"


def is_repo_task(task: TaskLike) -> bool:
    """Say whether the card is a repo task (it has parts); a section card or an umbrella has none."""
    return bool(getattr(task, "parts", ()))


def kuhys(title: str, parts: tuple[Part, ...] | list[Part] = ()) -> bool:
    """Say whether the work is kuhy's: a manual note, or a repo task with no part for Claude.

    A repo task's parts decide, not its title (a card with only manual parts is titled after the first),
    since a part whose asks kuhy answered is Claude's again (T1994).
    """
    return not any(part.actionable for part in parts) if parts else is_manual(title)


def told(run: RunState | None) -> frozenset[str] | None:
    """Return the keys of the parts the card's terminal session was given; None when no record says."""
    keys = run.extra.get("term_parts") if run is not None and run.stage == "term" else None
    return frozenset(map(str, keys)) if isinstance(keys, list) else None


def parts_of(task: TaskLike, run: RunState | None, *, working: bool) -> list[dict[str, Any]] | None:
    """Return the card's `parts`, None for a card that is not a repo task.

    built = ticked in the run, not yet deployed; done = ticked and the run shipped (DEPLOYED); human / held =
    never the run's; working = the first part still owed while the run works; every other part waits (todo).
    A terminal session works only on the parts it was given (`term/parts.py`): one it was not told of waits.
    """
    parts = getattr(task, "parts", ())
    if not parts:
        return None
    ticks = run.extra.get(TICKS, {}) if run is not None else {}
    done = set(ticks.get("done", ()))
    progress = ticks.get("progress", {})
    ticked = "done" if run is not None and run.stage in DEPLOYED else "built"
    given = told(run)
    out, current = [], working
    for part in parts:
        if part.held:
            state = "held"
        elif part.human:
            state = "human"
        elif part.key in done:
            state = ticked
        elif current and (given is None or part.key in given):
            state, current = "working", False
        else:
            state = "todo"
        out.append({"id": part.key, "title": part.title, "state": state, "steps": progress.get(part.key)})
        if SUGGESTED in part.body:
            out[-1]["suggested"] = True
        if part.human:
            out[-1] |= your_steps(part.title, part.body)
    return out


def is_suggested(task: TaskLike) -> bool:
    """Say whether the Activity app suggested the card or a part of it (an icon, and a filter of the board)."""
    return any(SUGGESTED in (body or "") for body in (task.body, *(p.body for p in getattr(task, "parts", ()))))


def manual_ask(task: TaskLike) -> str:
    """Return the card line for human work: the `Needs:` lines of its manual note or human parts (T1951)."""
    bodies = [task.body] if is_manual(task.title) else []
    bodies += [part.body for part in getattr(task, "parts", ()) if part.human]
    asks = dict.fromkeys(m.group(1) for body in bodies for m in _NEEDS.finditer(body or ""))
    return "yours: " + " · ".join(asks) if asks else NO_ASK
