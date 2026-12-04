"""T2646: a turn that ends over a live background shell job is blocked once and told to use `run_job`."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl.runner.hooks import stop_bg

if TYPE_CHECKING:
    from pathlib import Path

CLAUDE = 100


def _proc(root: Path, pid: int, comm: str, kids: tuple[int, ...] = (), ppid: int = 1) -> None:
    base = root / str(pid)
    (base / "task" / str(pid)).mkdir(parents=True)
    (base / "task" / str(pid) / "children").write_text(" ".join(map(str, kids)), encoding="utf-8")
    (base / "comm").write_text(comm + "\n", encoding="utf-8")
    (base / "stat").write_text(f"{pid} ({comm}) S {ppid} 0 0\n", encoding="utf-8")


@pytest.fixture
def proc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(stop_bg, "PROC", tmp_path)
    monkeypatch.setattr(stop_bg.os, "getpid", lambda: 300)
    monkeypatch.setattr(stop_bg.os, "getppid", lambda: 200)  # the hook's own `sh -c`
    return tmp_path


def test_t2646_a_live_job_blocks_the_first_stop_once(proc: Path) -> None:
    _proc(proc, CLAUDE, "claude", (200, 400))
    _proc(proc, 200, "sh", (300,), ppid=CLAUDE)
    _proc(proc, 300, "python3", ppid=200)
    _proc(proc, 400, "bash", (401,), ppid=CLAUDE)  # the Bash tool's job
    _proc(proc, 401, "python3", ppid=400)
    out = stop_bg.verdict({})
    assert out is not None
    assert out["decision"] == "block"
    assert "run_job" in str(out["reason"])
    assert stop_bg.verdict({"stop_hook_active": True}) is None  # the second stop passes


def test_t2646_no_job_passes(proc: Path) -> None:
    _proc(proc, CLAUDE, "claude", (200, 500))
    _proc(proc, 200, "sh", (300,), ppid=CLAUDE)
    _proc(proc, 300, "python3", ppid=200)
    _proc(proc, 500, "node")  # an MCP server is no job
    assert stop_bg.verdict({}) is None


def test_t2646_no_proc_fails_open(proc: Path) -> None:
    assert stop_bg.verdict({}) is None
