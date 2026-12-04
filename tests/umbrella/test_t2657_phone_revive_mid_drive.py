"""T2657: a child that failed its deploy only for the phone ships again mid-drive once the Pixel is back.

Live (2026-12-04): the Pixel was attached while 04ad52f9-0 and e5f5267e-0 still ran; their phone-only
children (T2649) waited for the whole umbrella to settle, since the revive loop restarted resting children
only and the phone watcher looks only at failed umbrellas.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from todoimpl.board import state as store
from todoimpl.board.state import RunState
from todoimpl.runner import phone
from todoimpl.umbrella import children, rest, revive
from todoimpl.umbrella.store import child_dir

if TYPE_CHECKING:
    from pathlib import Path

AWAY = "pushed, not deployed: deploy failed (exit 30): deploy_owner: phone 23181JEGR08034 unreachable"


def _pool(tmp_path: Path) -> children.Pool:
    pool = children.Pool.__new__(children.Pool)
    pool.ctx = SimpleNamespace(  # type: ignore[assignment]
        root=tmp_path, run_dir=tmp_path / "u", now=lambda: 100.0, cancelled=lambda: False
    )
    pool.kids, pool.threads = {}, {}
    return pool


def _failed(pool: children.Pool, cid: str, error: str) -> None:
    pool.kids[cid] = SimpleNamespace(done=False, repo=f"kuhyx/{cid}")  # type: ignore[assignment]
    st = RunState(task_id=cid, stage="failed", error=error, extra={"failed_stage": "shipping"})
    store.save(child_dir(pool.ctx.run_dir, cid), st)


Started = list[tuple[str, str]]


def _setup(tmp_path: Path, mp: pytest.MonkeyPatch, attached: set[str]) -> tuple[children.Pool, Started]:
    pool, started = _pool(tmp_path), []
    mp.setattr(pool, "start", lambda cid, st: started.append((cid, st.stage)), raising=False)

    mp.setattr(phone, "attached_serials", lambda *_a, **_k: attached)
    mp.setattr(phone, "adb_command", lambda: "adb")
    _failed(pool, "u-1", AWAY)
    _failed(pool, "u-2", "The gate is still red after 1 fix turn(s)")  # not the phone's: stays
    return pool, started


def test_t2657_phone_back_reships_only_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pool, started = _setup(tmp_path, monkeypatch, {phone.SERIAL})
    assert rest.revive(pool) == 1
    assert started == [("u-1", "shipping")]
    saved = store.load(child_dir(pool.ctx.run_dir, "u-1"))
    assert saved.stage == "shipping"
    assert saved.extra[revive.PHONE_RESHIPS] == 1
    assert store.load(child_dir(pool.ctx.run_dir, "u-2")).stage == "failed"


def test_t2657_phone_away_leaves_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pool, started = _setup(tmp_path, monkeypatch, set())
    assert rest.revive(pool) == 0
    assert started == []
    assert store.load(child_dir(pool.ctx.run_dir, "u-1")).stage == "failed"
