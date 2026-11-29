"""T2637: a child a free model's gateway failed goes back to work, once, and a running drive starts it.

Live (2026-11-29): kilo-gateway's login expired and answered 401 to three no-limit children (daily-limits,
sufler, plc-lab) before such a 401 waited on the retry ladder (545088e). Each spent its crash budget and sat
`failed`; Retry on the umbrella would also have reset every child that asked kuhy something. A drive's
start, its 30 s look while siblings work, its end and a server start each send such a child back.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from runnerfakes import Notes
from todoimpl.board import state as store
from todoimpl.runner import recovery, retry
from todoimpl.umbrella import children, rest, revive
from todoimpl.umbrella.store import child_dir

if TYPE_CHECKING:
    from pathlib import Path

CARD = "umbr0002-0"
KILO = (
    "The implement turn failed: free model error: 401 kilo-gateway/kilo-auto/free: auth — [kilo-gateway] All 1"
    " connection(s) authentication expired — please reconnect in the dashboard (HTTP 401)"
)
KUHY = "Rebase on origin/main conflicts in a.txt: resolve it in /wt, then Retry"
NOW = 1_800_000_000.0


def _failed(error: str, **extra: object) -> store.RunState:
    st = store.RunState(task_id="umbr0002-1", stage="failed", repo="kuhyx/plc-lab", error=error)
    st.extra.update(crash_retries=3, retries=2, **extra)
    return st


def test_t2637_a_gateway_failed_child_rests_due_now_on_its_stage() -> None:
    st = _failed(KILO, failed_stage="live_check")
    assert revive.revive(st, None, NOW) is True  # type: ignore[arg-type]  # the gateway case reads no files
    assert (st.stage, st.resume_at, st.error) == (retry.PAUSED, NOW, None)
    assert (st.extra["resume_stage"], st.extra["retry_kind"]) == ("live_check", "gateway")
    assert "crash_retries" not in st.extra
    assert "retries" not in st.extra


def test_t2637_with_no_stage_recorded_it_implements_again() -> None:
    st = _failed(KILO)
    assert revive.gateway_again(st, NOW) is True
    assert st.extra["resume_stage"] == "implement"


def test_t2637_a_second_gateway_failure_stays_failed_no_loop() -> None:
    st = _failed(KILO)
    assert revive.gateway_again(st, NOW) is True
    st.stage, st.error = "failed", KILO
    assert revive.gateway_again(st, NOW) is False
    assert st.stage == "failed"


def test_t2637_a_failure_that_is_not_the_gateways_is_left_alone() -> None:
    st = _failed(KUHY)
    assert revive.gateway_again(st, NOW) is False
    assert (st.stage, st.extra["crash_retries"]) == ("failed", 3)


def test_t2637_a_running_drive_starts_it_and_server_start_revives_a_failed_umbrella(tmp_path: Path) -> None:
    run_dir = tmp_path / CARD
    um = store.RunState(task_id=CARD, stage="failed", error="1 of 1 children need you: ...")
    um.extra.update(failed_stage="implement", umbrella={"width": 1, "kids": [], "rounds": []})
    store.save(run_dir, um)
    store.save(child_dir(run_dir, "umbr0002-1"), _failed(KILO))
    assert recovery.interrupted(tmp_path, Notes()) == [CARD]
    st = store.load(child_dir(run_dir, "umbr0002-1"))
    assert st is not None
    assert st.stage == retry.PAUSED
    assert not rest.waits(tmp_path, (st.resume_at or 0.0) + 1, st, noted=False)  # due: a drive starts it


def test_t2637_a_running_drive_starts_a_gateway_failed_child_within_its_look(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool = children.Pool.__new__(children.Pool)
    pool.ctx = SimpleNamespace(  # type: ignore[assignment]
        root=tmp_path, run_dir=tmp_path / "u", now=lambda: NOW, cancelled=lambda: False
    )
    pool.kids, pool.threads, started = {}, {}, []
    monkeypatch.setattr(pool, "start", lambda cid, _st: started.append(cid), raising=False)
    for n, error in ((1, KILO), (2, KUHY)):
        cid = f"u-{n}"
        pool.kids[cid] = SimpleNamespace(done=False, repo=f"kuhyx/r{n}")  # type: ignore[assignment]
        store.save(child_dir(pool.ctx.run_dir, cid), _failed(error))
    assert rest.revive(pool) == 1
    assert started == ["u-1"]
    saved = store.load(child_dir(pool.ctx.run_dir, "u-1"))
    assert saved is not None
    assert (saved.stage, saved.extra[revive.GATEWAY]) == (retry.PAUSED, 1)
