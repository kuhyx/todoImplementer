"""T2668: a drive whose pending child waits on its repo still revives its resting children.

Live (2026-12-05): a0aa663f-17 (tutor) waited for the tutor card's lock, so `Umbrella.go` polled `claim` every
2 s for an hour; `rest.revive` ran only in `pool.wait` after that loop, and seven siblings sat `paused_retry`
with their 5 min free-model timer long over.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from todoimpl.umbrella import run


def _drive(clock: list[float], polls: int) -> tuple[run.Umbrella, list[object]]:
    revived: list[object] = []
    left = [polls]
    u = run.Umbrella.__new__(run.Umbrella)
    pool: Any = SimpleNamespace(
        prime=lambda: None, unprime=lambda: None, wait=lambda _revive: None, detached=False
    )
    ctx = SimpleNamespace(now=lambda: clock[0], cancelled=lambda: False, inbox=list)
    u.d = SimpleNamespace(ctx=ctx, state=SimpleNamespace(stage="implement", extra={}))  # type: ignore[assignment]
    u.pool, u.rec, u.kids = pool, {"current": None}, {}

    def pending() -> list[str]:
        left[0] -= 1
        return ["u-17"] if left[0] >= 0 else []

    for name, fn in {
        "sync": lambda: None,
        "_drop": lambda: None,
        "resume": lambda **_kw: None,
        "pending": pending,
        "claim": lambda _width: [],  # the repo is another card's
        "_width": lambda: 3,
        "_let_go": lambda: None,
        "settle": lambda: "implement",
    }.items():
        setattr(u, name, fn)
    return u, revived


@pytest.fixture
def ticking(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    clock = [0.0]

    class Tick:
        def wait(self, seconds: float) -> bool:
            clock[0] += seconds
            return False

    monkeypatch.setattr(run.threading, "Event", Tick)
    return clock


def test_t2668_the_repo_wait_revives_resting_siblings(
    ticking: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    u, revived = _drive(ticking, polls=40)  # 40 polls of 2 s: 80 s of waiting on the repo
    monkeypatch.setattr(run.rest, "revive", revived.append)
    assert u.go() == "implement"
    assert len(revived) == 2  # once per REVIVE (30 s), not on every 2 s poll
    assert all(p is u.pool for p in revived)


def test_t2668_a_short_wait_does_not_look(ticking: list[float], monkeypatch: pytest.MonkeyPatch) -> None:
    u, revived = _drive(ticking, polls=3)
    monkeypatch.setattr(run.rest, "revive", revived.append)
    assert u.go() == "implement"
    assert revived == []
