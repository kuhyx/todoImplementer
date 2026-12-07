"""The one route chain a turn walks (T2531): the free credits, the plan, the free models, else a wait.

`credits.route` decides credits or plan (or the plan's wait); a run the plan cannot take goes on `free` when
`freeroute.eligible` says its repo is public and the gateway answers. Both the engine's queue (`admits`) and
the pipeline's turn (`choose`, `claim`) ask here, so a card is taken off the queue only when a turn can run.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.credits import route
from todoimpl.repotask import files
from todoimpl.umbrella.note import is_umbrella
from todoimpl.usage import hold

from . import foreign, freeok, freeroute, haikurescue, nowork, retry
from .files import INBOX

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState


def _free(root: Path, st: RunState | None) -> bool:
    """Say whether the run may go free now; a repo card's error tickets live in its parts (T2622)."""
    return (
        st is not None
        and not foreign.foreign(st.repo)  # not kuhy's repo: Opus on Claude (T2659)
        and not haikurescue.rescued(st)  # the free models failed it: Haiku runs it now (T2648)
        and not nowork.off_free(st)  # the free models handed in no working code: Claude runs it
        and freeroute.eligible(st)
        and not files.error_fix(root / st.task_id)
        and not _plan_held(root, st)
    )


def _plan_held(root: Path, st: RunState) -> bool:
    """Say whether a free umbrella rests on the plan limit with no note waiting (T2625).

    It rests there only when every child left waits on the plan (a private repo) or on kuhy (failed): the free
    route can run none of them, and taking it again at once re-drove the umbrella every few seconds.
    """
    return (
        st.stage == "paused_limit"
        and is_umbrella(st.note_body or "")
        and not (root / st.task_id / INBOX).exists()
    )


FREE_WAIT = 300.0  # seconds a free child waits for the free models before it asks again (T2632)
FREE_WAIT_WHY = "waiting for the free models: a free child never runs on Claude"


def free_child(st: RunState | None) -> bool:
    """Say whether the run is a `Tier: free` umbrella's public child: its turns run free or wait (T2632).

    kuhy, 2026-11-29: free tasks use no Claude limit, so the plan limit never pauses one and Claude never
    takes its turn when the free models are out. A child first checked while the free harness or gateway was
    out never got the `free_first` mark (live: dufs-cloud), so its `direct` verdict counts too.
    """
    if st is None or haikurescue.rescued(st) or nowork.off_free(st):  # the free models failed it (T2648)
        return False
    if foreign.foreign(st.repo):  # not kuhy's repo: Opus on Claude, never the free models (T2659)
        return False
    verdict = st.extra.get("verdict")  # `direct`: a Tier: free child, its `free_first` mark may be missing
    direct = isinstance(verdict, dict) and verdict.get("kind") == freeroute.DIRECT
    marked = bool(st.extra.get(freeroute.FREE_FIRST)) or direct
    return marked and freeok.free_text(st.repo, st.note_body)  # an app error is never free work (T2445)


def free_wait(st: RunState, until: float) -> retry.RetryLaterError | None:
    """Return how a free child rests when no route runs its turn: on the free models' timer, not the plan."""
    return retry.RetryLaterError(until, FREE_WAIT_WHY, "gateway") if free_child(st) else None


def _first(root: Path, st: RunState | None) -> bool:
    """Say whether a `Tier: free` umbrella's child goes free even while the plan could take it (T2623)."""
    return free_child(st) and _free(root, st)


def _or_free(root: Path, choice: route.Choice, st: RunState | None) -> route.Choice:
    if choice.route is not None or not _free(root, st):
        return choice
    return route.Choice(freeroute.FREE)


def _hold(root: Path, now: float, choice: route.Choice, card: str | None) -> route.Choice:
    """Apply the weekly holds: 90 % lets only high cards take the plan, 95 % and the daily allowance none."""
    if choice.route != route.PLAN or card is None:
        return choice
    if not hold.held(root, now, files.priority(root / card)):
        return choice
    return route.Choice(None, hold.until(root, now))


def choose(root: Path, now: float, st: RunState | None, card: str | None = None) -> route.Choice:
    """Return the route a turn of `st` (of `card` with no saved state) would take now; None = it waits."""
    if _first(root, st):
        return route.Choice(freeroute.FREE)
    if free_child(st):  # the free models are out: wait for them, never for (or on) the plan
        return route.Choice(None, now + FREE_WAIT)
    found = st.task_id if st is not None else card
    return _or_free(root, _hold(root, now, route.choose(root, now), found), st)


def claim(root: Path, now: float, card: str, st: RunState | None) -> route.Choice:
    """`route.claim` (counts a credit turn as running), else `free` when the run may go free."""
    if _first(root, st):  # before the claim: a credit turn counted as running would never end
        return route.Choice(freeroute.FREE)
    if free_child(st):
        return route.Choice(None, now + FREE_WAIT)
    return _or_free(root, _hold(root, now, route.claim(root, now, card), card), st)


def admits(root: Path, now: float, card: str) -> bool:
    """Say whether the queue may start `card` now: some route can run its turn."""
    return choose(root, now, store.load(root / card), card).route is not None
