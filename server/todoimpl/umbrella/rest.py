"""When an umbrella's resting children go on, and how the umbrella itself rests (T2625).

A child rests `paused_retry` (its own timer) or `paused_limit` (no route: the plan limit, a private repo).
Driving one before its wait is over only pauses it again at once, and skips its backoff: every drive of a
free umbrella restarted its plan-held children every few seconds, for days.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.runner import chain, retry
from todoimpl.runner.pipeline import LimitHitError

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState

RESTING = ("paused_limit", retry.PAUSED)


def waits(root: Path, now: float, st: RunState, *, noted: bool) -> bool:
    """Say whether a resting child still waits: its timer runs (no Retry or note) or no route can run it."""
    if st.stage not in RESTING:
        return False
    if st.stage == retry.PAUSED:
        return not noted and (st.resume_at or 0.0) > now
    return chain.choose(root, now, st).route is None


def pause(states: dict[str, RunState | None]) -> None:
    """Pause the umbrella when a child waits: on the first retry timer, else on the plan limit.

    A timer ends on its own, so a plan-held sibling must not hold a retrying child for days.
    """
    later = [s for s in states.values() if s is not None and s.stage == retry.PAUSED]
    if later:
        first = min(later, key=lambda s: s.resume_at or 0.0)
        why = str(first.extra.get("retry_reason") or "a child retries a failed turn")
        raise retry.RetryLaterError(first.resume_at or 0.0, why, str(first.extra.get("retry_kind", "turn")))
    limit = [s.resume_at or 0.0 for s in states.values() if s is not None and s.stage == "paused_limit"]
    if limit:
        raise LimitHitError(min(limit))
