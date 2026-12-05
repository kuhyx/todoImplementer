"""T2626: an umbrella child's gate job starts in the child's own run dir.

Live (2026-11-29): a no-limit child (kuhyx/home-guard) finished its work with `D:` and went to the board's
gate, which failed at once: "The gate job did not start: task 04ad52f9-6 has no worktree to run a job in".
`jobs.start` looked up `<root>/<card>`, but a child's run dir is `<umbrella run>/children/<card>`.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest
from todoimpl.board import state as store
from todoimpl.board.state import RunState
from todoimpl.peer.limits import Refusal
from todoimpl.runner import jobs, launch, shipgate

if TYPE_CHECKING:
    from pathlib import Path

CHILD = "umbr0001-3"


def _child(root: Path) -> Path:
    run = root / "umbr0001-0" / "children" / CHILD
    (run / "wt").mkdir(parents=True)
    store.save(run, RunState(task_id=CHILD, stage="gate", worktree=str(run / "wt"), repo="kuhyx/alpha"))
    return run


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    runs: list[Path] = []

    def start_unit(_unit: str, run_dir: Path, _module: str, *_args: str) -> tuple[int | None, str]:
        runs.append(run_dir)
        return None, ""

    monkeypatch.setattr(launch, "start_unit", start_unit)
    return runs


def test_t2626_a_childs_job_starts_in_its_own_run_dir(tmp_path: Path, started: list[Path]) -> None:
    run = _child(tmp_path)
    jobs.start(tmp_path, CHILD, "true", "gate", run=run)
    assert started == [run]
    assert jobs.active(run) is not None


def test_t2626_a_card_with_no_run_anywhere_is_not_found(tmp_path: Path, started: list[Path]) -> None:
    _child(tmp_path)  # without the run dir the child is found under its umbrella since T2666
    with pytest.raises(Refusal, match="no worktree"):
        jobs.start(tmp_path, "umbr0001-9", "true", "gate")
    assert started == []


def test_t2626_the_gate_hands_jobs_its_run_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = _child(tmp_path)
    seen: dict[str, Any] = {}

    def start(
        root: Path,
        card: str,
        _command: str,
        name: str = "",
        *,
        run: Path | None = None,
        limit: float | None = 1.0,
    ) -> dict[str, Any]:
        seen.update(root=root, card=card, name=name, run=run, limit=limit)
        raise Refusal("stop here")

    monkeypatch.setattr(jobs, "start", start)
    monkeypatch.setattr(jobs, "active", lambda _run: None)
    monkeypatch.setattr(shipgate, "job_command", lambda *_a: "true")
    st = store.load(run)
    d = SimpleNamespace(ctx=SimpleNamespace(root=tmp_path, run_dir=run), state=st, save=lambda: None)
    with pytest.raises(Exception, match="stop here"):
        shipgate._run(d, "make test")
    # no session limit on the gate job: shipgate has its own timeout (T2667)
    assert seen == {"root": tmp_path, "card": CHILD, "name": shipgate.NAME, "run": run, "limit": None}
