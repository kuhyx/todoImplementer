"""The tick refuses `done` while the worktree holds no work (card 3f9de200-0, kuhy 2026-12-07)."""

from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

import pytest
from todoimpl.repotask import change, files, tick
from todoimpl.repotask.model import Part
from todoimpl.todo_mcp.items import Item

if TYPE_CHECKING:
    from pathlib import Path

KEY = "aaaa1111-0"
PART = Part(
    KEY, "aaaa1111", 0, title="graph", body="b", priority="medium", done_check=None, human=False, held=False
)
ITEM = Item("deadbeef", 0, "demo", "body", "kuhyx/demo", "todo", None, "kuhy", parts=(PART,))


def _git(wt: Path, *args: str) -> str:
    argv = ["git", "-C", str(wt), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args]
    return subprocess.run(argv, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def run_dir(tmp_path: Path) -> Path:
    """Make a run dir whose state.json names a git worktree at its base commit."""
    wt = tmp_path / "wt"
    wt.mkdir()
    _git(wt, "init", "-q")
    (wt / "app.txt").write_text("one\n", encoding="utf-8")
    (wt / ".gitignore").write_text("build/\n", encoding="utf-8")
    _git(wt, "add", "-A")
    _git(wt, "commit", "-qm", "base")
    run = tmp_path / "run"
    run.mkdir()
    state = {"worktree": str(wt), "base_sha": _git(wt, "rev-parse", "HEAD")}
    (run / "state.json").write_text(json.dumps(state), encoding="utf-8")
    files.snapshot(run, ITEM)
    return run


def test_done_is_refused_while_the_worktree_is_its_base(run_dir: Path) -> None:
    with pytest.raises(files.PartError, match="no change against its base"):
        files.mark_done(run_dir, KEY)
    assert files.read(run_dir).done == ()


def test_an_ignored_file_is_no_work(run_dir: Path) -> None:
    (run_dir.parent / "wt/build").mkdir()
    (run_dir.parent / "wt/build/out.bin").write_text("x", encoding="utf-8")
    with pytest.raises(files.PartError):
        files.mark_done(run_dir, KEY)


@pytest.mark.parametrize("how", ["edit", "new file", "commit"])
def test_any_change_lets_the_tick_through(run_dir: Path, how: str) -> None:
    wt = run_dir.parent / "wt"
    target = wt / ("app.txt" if how == "edit" else "graph.dart")
    target.write_text("two\n", encoding="utf-8")
    if how == "commit":
        _git(wt, "add", "-A")
        _git(wt, "commit", "-qm", "work")
    files.mark_done(run_dir, KEY)
    assert files.read(run_dir).done == (KEY,)


def test_no_code_ticks_with_its_reason_and_untick_drops_it(run_dir: Path) -> None:
    assert tick.main([str(run_dir), "done", KEY, "--no-code", "closed the alert on GitHub"]) == 0
    assert files.read(run_dir).no_code == {KEY: "closed the alert on GitHub"}
    files.untick(run_dir, [KEY])
    assert files.read(run_dir) == files.Ticks()


def test_the_cli_explains_the_refusal(run_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert tick.main([str(run_dir), "done", KEY]) == 1
    assert "--no-code" in capsys.readouterr().err


def test_git_trouble_fails_open(tmp_path: Path) -> None:
    assert change.changed(tmp_path, "HEAD") is None
    assert change.changed(tmp_path / "missing", "HEAD") is None
    assert change.run_changed(tmp_path) is None
