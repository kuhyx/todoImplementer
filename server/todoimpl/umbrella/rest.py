"""When an umbrella's resting children go on, and how the umbrella itself rests (T2625).

A child rests `paused_retry` (its own timer) or `paused_limit` (no route: the plan limit, a private repo).
Driving one before its wait is over only pauses it again at once, and skips its backoff: every drive of a
free umbrella restarted its plan-held children every few seconds, for days.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.runner import chain, phone, retry
from todoimpl.runner.pipeline import LimitHitError

from .revive import gateway_again, phone_again, phone_due
from .store import child_dir
from .view import child_state

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState

    from .children import Pool

RESTING = ("paused_limit", retry.PAUSED)


def waits(root: Path, now: float, st: RunState, *, noted: bool) -> bool:
    """Say whether a resting child still waits: its timer runs (no Retry or note) or no route can run it."""
    if st.stage not in RESTING:
        return False
    if st.stage == retry.PAUSED:
        return not noted and (st.resume_at or 0.0) > now
    return chain.choose(root, now, st).route is None


def _timer(st: RunState, now: float) -> tuple[float, str, str]:
    """Return when a waiting child asks again, why, and the reason icon's kind."""
    if st.stage == retry.PAUSED:
        why = str(st.extra.get("retry_reason") or "a child retries a failed turn")
        return st.resume_at or 0.0, why, str(st.extra.get("retry_kind", "turn"))
    return now + chain.FREE_WAIT, chain.FREE_WAIT_WHY, "gateway"  # a free child held before T2632


def revive(pool: Pool) -> int:
    """Start every resting child whose wait is over while its siblings still work; return how many (T2634).

    A drive looked only when it began, then waited for every running child: a child whose retry timer ended
    sat idle until the slowest sibling's turn was over (live: 28 children due up to an hour, none running).
    """
    if pool.ctx.cancelled():
        return 0
    root, now, started = pool.ctx.root, pool.ctx.now(), 0
    phone_back: bool | None = None  # one adb look per pass, and only when a child waits on the phone
    for cid, kid in pool.kids.items():
        if kid.done or pool.running(cid):
            continue
        st = child_state(pool.ctx.run_dir, cid)
        if st is not None and gateway_again(st, now):  # a gateway failure is not the child's (T2637)
            store.save(child_dir(pool.ctx.run_dir, cid), st)
        if st is not None and phone_due(st):  # T2657: the Pixel is back while siblings still work
            if phone_back is None:
                phone_back = phone.SERIAL in phone.attached_serials(phone.adb_command())
            if phone_back and phone_again(st):
                store.save(child_dir(pool.ctx.run_dir, cid), st)
                pool.start(cid, st)
                started += 1
                continue
        if st is not None and st.stage in RESTING and not waits(root, now, st, noted=False):
            pool.start(cid, st)
            started += 1
    return started


def pause(states: dict[str, RunState | None], now: float) -> None:
    """Pause the umbrella when a child waits: on the first retry timer, else on the plan limit.

    A timer ends on its own, so a plan-held sibling must not hold a retrying child for days. A free child
    never rests on the plan limit: one paused there before T2632 waits for the free models like a timer.
    """
    live = [s for s in states.values() if s is not None]
    free = [s for s in live if s.stage == "paused_limit" and chain.free_child(s)]
    later = [_timer(s, now) for s in live if s.stage == retry.PAUSED] + [_timer(s, now) for s in free]
    if later:
        raise retry.RetryLaterError(*min(later))
    limit = [s.resume_at or 0.0 for s in live if s.stage == "paused_limit"]
    if limit:
        raise LimitHitError(min(limit))
