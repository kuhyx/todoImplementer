"""T2634: a resting child whose wait is over starts while its siblings still work, not after the slowest.

Live (2026-11-29): 28 children of the no-limit umbrella sat `paused_retry`, most due up to an hour earlier.
A drive looked at resting children only when it began, then waited for every running child, so a due one
idled until the longest sibling turn was over.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from todoimpl.board import state as store
from todoimpl.board.state import RunState
from todoimpl.runner import retry
from todoimpl.umbrella import children, rest
from todoimpl.umbrella.store import child_dir

if TYPE_CHECKING:
    from pathlib import Path


def _pool(tmp_path: Path, now: float, *, cancelled: bool = False) -> children.Pool:
    pool = children.Pool.__new__(children.Pool)
    pool.ctx = SimpleNamespace(  # type: ignore[assignment]
        root=tmp_path, run_dir=tmp_path / "u", now=lambda: now, cancelled=lambda: cancelled
    )
    pool.kids, pool.threads = {}, {}
    return pool


def _resting(pool: children.Pool, cid: str, until: float) -> None:
    pool.kids[cid] = SimpleNamespace(done=False, repo=f"kuhyx/{cid}")  # type: ignore[assignment]
    st = RunState(task_id=cid, stage=retry.PAUSED, resume_at=until)
    store.save(child_dir(pool.ctx.run_dir, cid), st)


def test_t2634_only_a_due_resting_child_starts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pool, started = _pool(tmp_path, 100.0), []
    monkeypatch.setattr(pool, "start", lambda cid, _st: started.append(cid), raising=False)
    _resting(pool, "u-1", 50.0)  # due
    _resting(pool, "u-2", 500.0)  # still waits
    _resting(pool, "u-3", 50.0)  # due, but its drive runs already
    pool.threads["u-3"] = alive = threading.Thread(target=threading.Event().wait, args=(5,), daemon=True)
    alive.start()
    assert rest.revive(pool) == 1
    assert started == ["u-1"]
    assert rest.revive(_pool(tmp_path, 100.0, cancelled=True)) == 0


def test_t2634_the_drive_revives_while_a_sibling_still_runs(tmp_path: Path) -> None:
    pool, looks = _pool(tmp_path, 0.0), []
    done = threading.Event()
    pool.threads["u-1"] = sibling = threading.Thread(target=done.wait, args=(5,), daemon=True)
    sibling.start()

    def revive(p: children.Pool) -> None:
        looks.append(p)
        done.set()  # the slow sibling ends after the first look

    pool.wait(revive, every=0.01)
    assert looks
    assert looks[0] is pool
    assert pool.threads == {}
