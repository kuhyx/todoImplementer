"""T2667: a session's `run_job` is stopped past its limit; the board's gate job keeps its own timeout.

Live (2026-12-05): ab42e0a7-0's live check ran `run_job` on a loop waiting for `EXIT` in a log whose build had
been killed, so nothing would ever write it: the card waited on "job ab42-slot-dart-wait" with no end.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.board.state import RunState
from todoimpl.runner import dartside, jobhost, jobs, launch
from todoimpl.runner.turnhost import Stop

if TYPE_CHECKING:
    import pytest


def _invoke(run: Path, jid: str, command: str, limit: float | None) -> None:
    (run / jobhost.DIR).mkdir(parents=True, exist_ok=True)
    body = {"cwd": str(run), "env": dict(os.environ), "command": command, "limit": limit}
    jobhost.path(run, jid, ".invoke.json").write_text(json.dumps(body), encoding="utf-8")


def _exit(run: Path, jid: str) -> dict[str, object]:
    return json.loads(jobhost.path(run, jid, ".exit.json").read_text(encoding="utf-8"))


def test_t2667_a_job_past_its_limit_is_stopped_and_says_why(tmp_path: Path) -> None:
    _invoke(tmp_path, "a1", "while ! test -f never && ((SECONDS < 90)); do sleep 0.1; done", 0.5)
    jobhost.run(tmp_path, "a1", Stop())
    record = _exit(tmp_path, "a1")
    assert record["code"] == jobhost.OVER
    assert record["error"] == "the job ran over 0.5 s and was stopped"
    (tmp_path / jobs.JOB).write_text(json.dumps({"id": "a1", "command": "wait"}), encoding="utf-8")
    assert jobs.take(tmp_path).startswith("job a1 (wait) exited 124 (the job ran over 0.5 s and was stopped)")


def test_t2667_a_job_within_its_limit_or_with_none_ends_as_it_does(tmp_path: Path) -> None:
    _invoke(tmp_path, "b1", "exit 3", 30.0)
    jobhost.run(tmp_path, "b1", Stop())
    _invoke(tmp_path, "b2", "exit 0", None)
    jobhost.run(tmp_path, "b2", Stop())
    assert (_exit(tmp_path, "b1")["code"], _exit(tmp_path, "b2")["code"]) == (3, 0)
    assert "error" not in _exit(tmp_path, "b1")


def test_t2667_a_sessions_job_gets_the_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = tmp_path / "abcd0001-0"
    (run / "wt").mkdir(parents=True)
    store.save(
        run, RunState(task_id="abcd0001-0", stage="implement", worktree=str(run / "wt"), repo="kuhyx/a")
    )
    seen: list[dict[str, object]] = []

    def start_unit(_unit: str, run_dir: Path, _module: str, jid: str) -> tuple[int | None, str]:
        seen.append(json.loads(jobhost.path(run_dir, jid, ".invoke.json").read_text(encoding="utf-8")))
        return None, ""

    monkeypatch.setattr(launch, "start_unit", start_unit)
    jobs.start(tmp_path, "abcd0001-0", "true")
    jobs.drop(run)
    jobs.start(tmp_path, "abcd0001-0", "true", "gate", limit=None)
    assert [invoke["limit"] for invoke in seen] == [jobs.SESSION_LIMIT, None]


def test_a_job_runs_under_the_dart_host_when_it_is_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program = Path.home() / dartside.BUILT / "run_hosts/bundle/bin/run_host"
    program.parent.mkdir(parents=True)
    program.touch()
    seen: list[list[str]] = []
    monkeypatch.setattr(launch, "direct", lambda: False)
    monkeypatch.setattr(launch, "_run", lambda argv, **_: seen.append(argv) or SimpleNamespace(returncode=0))
    assert launch.start_unit("u", tmp_path, jobs.HOST, "a1") == (None, "")
    launch.start_unit("u", tmp_path, "todoimpl.runner.gatehost", "x")
    assert seen[0][-5:] == ["--", str(program), "jobhost", str(tmp_path), "a1"]
    assert seen[1][-3:] == ["todoimpl.runner.gatehost", str(tmp_path), "x"]
