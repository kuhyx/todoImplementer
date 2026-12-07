"""A free implement turn that left no work goes back to implement, off the free route (card 3f9de200-0)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from todoimpl.board.state import RunState
from todoimpl.repotask import files
from todoimpl.runner import chain, nowork
from todoimpl.runner.files import write_json

KEY = "aaaa1111-0"


def _git(wt: Path, *args: str) -> str:
    argv = ["git", "-C", str(wt), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args]
    return subprocess.run(argv, check=True, capture_output=True, text=True).stdout.strip()


def _driver(tmp_path: Path, route: str = "free") -> Any:
    wt = tmp_path / "wt"
    wt.mkdir(parents=True)
    _git(wt, "init", "-q")
    (wt / "app.txt").write_text("one\n", encoding="utf-8")
    _git(wt, "add", "-A")
    _git(wt, "commit", "-qm", "base")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / files.PARTS).write_text(f'[{{"key": "{KEY}", "title": "t", "human": false, "held": false}}]')
    write_json(run_dir / files.DONE, {"done": [KEY], "steps": {}})  # the empty turn's tick
    st = RunState("3f9de200-0", "live_check", worktree=str(wt), base_sha=_git(wt, "rev-parse", "HEAD"))
    st.sessions["implement"] = {"session_id": "s1", "route": route}
    st.sessions["live_check"] = {"session_id": "s2", "route": "free"}
    st.sessions["spec"] = {"session_id": "s3", "route": "plan"}
    seen: list[str] = []
    return SimpleNamespace(state=st, ctx=SimpleNamespace(run_dir=run_dir), activity=seen.append, seen=seen)


def test_an_empty_free_turn_goes_back_to_implement_off_the_free_route(tmp_path: Path) -> None:
    d = _driver(tmp_path)
    assert nowork.guard(d) == "implement"
    assert nowork.off_free(d.state)
    assert files.read(d.ctx.run_dir).done == ()
    assert set(d.state.sessions) == {"spec"}  # every free session is dropped: none resumes on Claude
    assert d.state.extra["failure_tail"] == nowork.TAIL
    assert d.seen == [nowork.WHY]
    assert nowork.guard(d) is None  # once: the Claude turn's result goes to the live check as usual


@pytest.mark.parametrize("case", ["work", "plan route", "no code part"])
def test_the_live_check_runs_otherwise(tmp_path: Path, case: str) -> None:
    d = _driver(tmp_path, route="plan" if case == "plan route" else "free")
    if case == "work":
        (Path(d.state.worktree) / "graph.dart").write_text("x", encoding="utf-8")
    if case == "no code part":
        write_json(d.ctx.run_dir / files.DONE, {"done": [KEY], "steps": {}, "no_code": {KEY: "why"}})
    assert nowork.guard(d) is None
    assert not nowork.off_free(d.state)


def test_a_bounce_after_free_work_takes_the_run_off_the_free_route(tmp_path: Path) -> None:
    d = _driver(tmp_path)
    nowork.bounce(d)
    assert nowork.off_free(d.state)
    plan = _driver(tmp_path / "p", route="plan")
    nowork.bounce(plan)
    assert not nowork.off_free(plan.state)


def test_an_off_free_run_never_counts_as_a_free_child(tmp_path: Path) -> None:
    st = RunState("x-0", "implement", repo="kuhyx/wake-alarm", note_body="Tier: free")
    st.extra[nowork.KEY] = True
    assert not chain.free_child(st)
