"""T2666: an umbrella child's session can `run_job`; the board finds its run dir under the umbrella's.

Live (2026-12-04/05): every `run_job` of an umbrella child was refused "task <child> has no worktree to run
a job in" (e96792cb-2: 167 times, 7a6a78a6-3 in its implement and live check). The peer endpoint names only
the card, and `jobs.start` looked at `<root>/<card>`; T2626 fixed only the board's gate job, which passes its
run dir.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest
from todoimpl.board import state as store
from todoimpl.board.state import RunState
from todoimpl.http import peer
from todoimpl.runner import jobs, launch

if TYPE_CHECKING:
    from pathlib import Path

CHILD = "umbr0001-3"


def _child(root: Path) -> Path:
    run = root / "umbr0001-0" / "children" / CHILD
    (run / "wt").mkdir(parents=True)
    store.save(run, RunState(task_id=CHILD, stage="implement", worktree=str(run / "wt"), repo="kuhyx/alpha"))
    return run


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    runs: list[Path] = []

    def start_unit(_unit: str, run_dir: Path, _module: str, *_args: str) -> tuple[int | None, str]:
        runs.append(run_dir)
        return None, ""

    monkeypatch.setattr(launch, "start_unit", start_unit)
    return runs


def test_t2666_a_childs_session_job_starts_in_the_childs_run_dir(tmp_path: Path, started: list[Path]) -> None:
    run = _child(tmp_path)
    hub, who = SimpleNamespace(root=tmp_path), SimpleNamespace(card=CHILD)
    job = peer._job(cast("Any", hub), cast("Any", who), {"command": "flutter test", "name": "tests"})
    assert job["message"].startswith(f"job {job['id']} started")
    assert started == [run]
    assert jobs.active(run) is not None  # the child's drive holds on this and resumes the session


def test_t2666_a_top_level_card_keeps_its_own_run_dir(tmp_path: Path) -> None:
    _child(tmp_path)
    top = tmp_path / "abcd0001-0"
    top.mkdir()
    store.save(top, RunState(task_id="abcd0001-0", stage="implement", worktree=str(top), repo="kuhyx/beta"))
    assert jobs.run_of(tmp_path, "abcd0001-0") == top
    assert jobs.run_of(tmp_path, CHILD) == tmp_path / "umbr0001-0" / "children" / CHILD
    assert jobs.run_of(tmp_path, "gone0001-0") == tmp_path / "gone0001-0"
