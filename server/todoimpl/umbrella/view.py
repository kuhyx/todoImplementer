"""Child rows of an umbrella, read from the child run dirs: one server-computed status per child.

Used by the board overlay (what the drawer and the card counts show) and by the runner's settle step.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.board.status import WAITS_FOR, compute
from todoimpl.board.umbrella import VIEW
from todoimpl.runner.files import CHILDREN_DIR
from todoimpl.runner.pipeline import WORK_STAGES

from . import issues
from .store import RECORD, child_dir

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from todoimpl.board.card import Context
    from todoimpl.board.state import RunState


@dataclass(frozen=True)
class KidTask:
    """A child as the board's `compute` sees a note."""

    id: str
    title: str
    repo: str
    status: str
    body: str = ""
    priority: str = "medium"
    done_check: str | None = None
    created_by: str = "claude"


def child_state(run_dir: Path, cid: str) -> RunState | None:
    """Load a child's state; an unreadable one reads as a failed run that says why."""
    try:
        return store.load(child_dir(run_dir, cid))
    except StateError as exc:
        return store.RunState(task_id=cid, stage="failed", error=str(exc))


def _row(  # noqa: PLR0913 - one child row from its parts
    kid: dict[str, Any],
    child: RunState | None,
    counts: dict[str, int],
    *,
    live: bool,
    limit_until: float | None,
    waits_on: str | None = None,
) -> dict[str, Any]:
    task = KidTask(kid["id"], kid["title"], kid["repo"], "done" if kid["done"] else "todo")
    working = live and child is not None and child.stage in (*WORK_STAGES, "shipping") and waits_on is None
    verdict = child.extra.get("verdict") if child is not None else None
    status = compute(task, child, working, limit_until).value
    return {
        "id": kid["id"],
        "repo": kid["repo"],
        "title": kid["title"],
        "status": status,
        **({"waits_on": waits_on} if waits_on is not None and status in ("queued", "backlog") else {}),
        "stage": child.stage if child is not None else None,
        "round": child.extra.get("umbrella_round") if child is not None else None,
        "verdict": verdict.get("kind") if isinstance(verdict, dict) else None,
        "free": child.extra.get("free") if child is not None else None,
        "error": child.error if child is not None else None,
        "cost_usd": child.cost_usd if child is not None else 0,
        "issues": counts.get(kid["repo"], 0),
    }


type Loaded = list[tuple[dict[str, Any], RunState | None]]  # each child of the record with its state


def _loaded(run_dir: Path, st: RunState) -> Loaded:
    """Return each child with its state (`peek`: read only), read once: the rows and the wait line share the one read."""
    base = os.path.join(run_dir, CHILDREN_DIR)  # noqa: PTH118 - no Path per child on the board's path
    out: Loaded = []
    for kid in st.extra.get(RECORD, {}).get("kids", []):
        try:
            child = store.peek(os.path.join(base, kid["id"]))  # noqa: PTH118
        except StateError as exc:  # as `child_state`: an unreadable one reads as a failed run that says why
            child = store.RunState(task_id=kid["id"], stage="failed", error=str(exc))
        out.append((kid, child))
    return out


def rows(  # noqa: PLR0913 - the umbrella, the board's view of it, and its children when already read
    run_dir: Path,
    st: RunState,
    *,
    live: bool,
    limit_until: float | None,
    waits: Mapping[str, str] | None = None,
    loaded: Loaded | None = None,
) -> tuple[list[dict[str, Any]], float]:
    """Return (a row per child in the umbrella's order, the children's summed cost).

    `waits` = child run id -> the run of its repo it waits on (per-repo lock): that child reads as queued.
    """
    counts = issues.counts(run_dir)
    out, cost = [], 0.0
    for kid, child in _loaded(run_dir, st) if loaded is None else loaded:
        out.append(
            _row(
                kid, child, counts, live=live, limit_until=limit_until, waits_on=(waits or {}).get(kid["id"])
            )
        )
        cost += child.cost_usd if child is not None else 0.0
    return out, cost


def child_wait(run_dir: Path, st: RunState, loaded: Loaded | None = None) -> dict[str, Any] | None:
    """Return the longest-waiting wait of a child (a check queued on the build lock, T2185), or None."""
    kids = (child for _, child in (_loaded(run_dir, st) if loaded is None else loaded))
    waits = [w for kid in kids if kid is not None and isinstance(w := kid.extra.get(WAITS_FOR), dict)]
    return min(waits, key=lambda w: w.get("since") or 0.0) if waits else None


def overlay(
    run_dir: Path,
    st: RunState,
    *,
    live: bool,
    limit_until: float | None,
    waits: Mapping[str, str] | None = None,
) -> RunState:
    """Return the umbrella run with its child rows attached and the children's cost added (not saved)."""
    if RECORD not in st.extra:
        return st
    loaded = _loaded(run_dir, st)
    found, cost = rows(run_dir, st, live=live, limit_until=limit_until, waits=waits, loaded=loaded)
    extra = {**st.extra, VIEW: {"rows": found}}
    if WAITS_FOR not in extra and (wait := child_wait(run_dir, st, loaded)) is not None:
        extra[WAITS_FOR] = wait  # the umbrella's line names what its children queue on
    return replace(st, extra=extra, cost_usd=round(st.cost_usd + cost, 6))


def overlay_for(context: Callable[[], Context], run_dir: Path, st: RunState) -> RunState:
    """`overlay` for a run that may be an umbrella: the live set and the limit come from the board context."""
    if RECORD not in st.extra:
        return st
    ctx = context()
    until = ctx.limit.until if ctx.limit.holds else None
    return overlay(run_dir, st, live=st.task_id in ctx.live, limit_until=until)
