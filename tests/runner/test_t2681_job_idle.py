"""T2681: a session's job that only waits and writes nothing is stopped with the reason, well before 1 h.

Live (2026-12-07): d3142f69-0's session ran its slot build chain outside the job; the chain died at its first
stage (dart rc=42) and the job `until grep -q ALLDONE ps_chain.out; do sleep 5; done` polled for a marker that
nothing would write, so the high-priority card read "job slot-build-chain waiting" until kuhy stopped it.
"""

from __future__ import annotations

import json
import os
import sys
from typing import TYPE_CHECKING

import pytest
from todoimpl.board import state as store
from todoimpl.board.state import RunState
from todoimpl.runner import jobhost, jobidle, jobs, launch
from todoimpl.runner.turnhost import Stop

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture(autouse=True)
def _fast_looks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobidle, "SAMPLE", 0.1)
    # The board's gate runs these tests in a `todoimpl-job-*` unit whose cgroup holds pytest and make: look
    # at the job's child processes only, as outside a unit.
    monkeypatch.setattr(jobidle, "_unit_pids", lambda: None)


def _run(run: Path, jid: str, command: str, idle: float | None) -> dict[str, object]:
    (run / jobhost.DIR).mkdir(parents=True, exist_ok=True)
    body = {"cwd": str(run), "env": dict(os.environ), "command": command, "limit": 30.0, "idle": idle}
    jobhost.path(run, jid, ".invoke.json").write_text(json.dumps(body), encoding="utf-8")
    jobhost.run(run, jid, Stop())
    return json.loads(jobhost.path(run, jid, ".exit.json").read_text(encoding="utf-8"))


def test_t2681_the_live_marker_poll_is_stopped_and_says_why(tmp_path: Path) -> None:
    record = _run(tmp_path, "a1", "until grep -q ALLDONE ps_chain.out 2>/dev/null || ((SECONDS > 90)); do sleep 0.3; done", 0.6)
    assert record["code"] == jobhost.OVER
    error = str(record["error"])
    assert error.startswith("the job only waited (bash")
    assert "sleep" in error
    assert "wrote no output for 0.6 s" in error
    assert "run the work itself in the job" in error


def test_t2681_output_keeps_a_waiting_job_alive(tmp_path: Path) -> None:
    record = _run(tmp_path, "b1", "for i in $(seq 1 12); do echo $i; sleep 0.1; done", 0.5)
    assert record == {"code": 0, "ended": record["ended"]}


def test_t2681_silent_real_work_is_not_idle(tmp_path: Path) -> None:
    record = _run(tmp_path, "c1", f"{sys.executable} -c 'import time; time.sleep(1.5)'", 0.4)
    assert record == {"code": 0, "ended": record["ended"]}


def test_t2681_no_idle_limit_waits_as_before(tmp_path: Path) -> None:
    record = _run(tmp_path, "d1", "sleep 1", None)
    assert record == {"code": 0, "ended": record["ended"]}


def test_t2681_names_sees_the_jobs_own_processes() -> None:
    import subprocess  # noqa: PLC0415 - only this test spawns directly

    proc = subprocess.Popen(["bash", "-c", "sleep 5; true"])
    try:
        for _ in range(50):
            if "sleep" in (found := jobidle.names(proc.pid)):
                break
            subprocess.run(["sleep", "0.02"], check=True)
        assert found == ["bash", "sleep"]
    finally:
        proc.kill()
        proc.wait()


def test_t2681_a_sessions_job_gets_the_idle_limit_and_the_gate_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = tmp_path / "abcd0003-0"
    (run / "wt").mkdir(parents=True)
    store.save(
        run, RunState(task_id="abcd0003-0", stage="implement", worktree=str(run / "wt"), repo="kuhyx/a")
    )
    seen: list[object] = []

    def start_unit(_unit: str, run_dir: Path, _module: str, jid: str) -> tuple[int | None, str]:
        seen.append(
            json.loads(jobhost.path(run_dir, jid, ".invoke.json").read_text(encoding="utf-8"))["idle"]
        )
        return None, ""

    monkeypatch.setattr(launch, "start_unit", start_unit)
    jobs.start(tmp_path, "abcd0003-0", "make build")
    jobs.drop(run)
    jobs.start(tmp_path, "abcd0003-0", "make gate", "gate", limit=None)
    assert seen == [jobs.IDLE_LIMIT, None]
