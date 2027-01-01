"""One task over several repos is one card whose session has a worktree of each (kuhy, 2027-01-01, 90e6bbdc-0)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from todoimpl import manyrepo
from todoimpl.board.state import RunState
from todoimpl.runner import manytrees, reopen, symindex, worktree
from todoimpl.runner.files import NeedsYouError
from todoimpl.runner.pipeline import Ctx
from todoimpl.term import driver as term_driver
from todoimpl.term import host
from todoimpl.todo_mcp.items import Item

CARD = "90e6bbdc-0"


def _git(cwd: Path, *args: str) -> None:
    who = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null"]
    subprocess.run(["git", *who, *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def clones(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Two local clones, `one` and `two`; any other repo cannot be had."""
    src = tmp_path / "src"
    for name in ("one", "two"):
        origin = tmp_path / "origin" / name
        origin.mkdir(parents=True)
        _git(origin, "init", "-q", "-b", "main")
        (origin / "README.md").write_text(name)
        _git(origin, "add", "-A")
        _git(origin, "commit", "-qm", "first")
        src.mkdir(exist_ok=True)
        _git(src, "clone", "-q", str(origin), name)

    def repo_dir(repo: str, **_kw: object) -> Path:
        path = src / repo.split("/")[1]
        if not path.is_dir():
            raise NeedsYouError(f"no clone of {repo}")
        return path

    monkeypatch.setattr(worktree, "repo_dir", repo_dir)
    monkeypatch.setattr(symindex, "start", lambda _path: None)
    return src


def _drive(root: Path, repos: list[str], monkeypatch: pytest.MonkeyPatch) -> tuple[RunState, list[Path]]:
    cwds: list[Path] = []
    monkeypatch.setattr(host, "alive", lambda _card: False)
    monkeypatch.setattr(host, "start", lambda _card, cwd, _run, _line: cwds.append(cwd))
    run_dir = root / CARD
    run_dir.mkdir(parents=True, exist_ok=True)
    body = manyrepo.with_repos("make the icons blue", repos)
    item = Item("90e6bbdc", 0, "Blue icons", body, None, "todo", None)
    ctx = Ctx(root, run_dir, None, lambda _e: None, lambda _h: None, lambda: 1.0, lambda: False, 1.0, list)  # type: ignore[arg-type]
    st = RunState(CARD, "spec")
    term_driver.TermDriver(ctx, st, item).run()
    return st, cwds


def test_the_session_starts_beside_a_worktree_of_each_repo(
    tmp_path: Path, clones: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "runs"
    st, cwds = _drive(root, ["kuhyx/one", "kuhyx/two", "kuhyx/gone"], monkeypatch)
    run = root / CARD
    assert (st.stage, st.error, cwds) == ("term", None, [run])  # one session, not one per repo
    assert [(run / f"wt-{n}" / "README.md").read_text() for n in ("one", "two")] == ["one", "two"]
    told = (run / term_driver.SYSTEM).read_text()
    assert f"- kuhyx/one: {run}/wt-one\n- kuhyx/two: {run}/wt-two\n" in told
    assert "- kuhyx/gone: no worktree (no clone of kuhyx/gone)" in told
    assert "Check every repo" in told
    prompt = (run / host.PROMPT).read_text()
    assert prompt == "Blue icons\n\nmake the icons blue"  # his words alone

    (run / "wt-one" / "edit").write_text("x")  # Retry: a tree with work in it stays as it is
    _drive(root, ["kuhyx/one", "kuhyx/two"], monkeypatch)
    assert (run / "wt-one" / "edit").read_text() == "x"


def test_no_worktree_at_all_is_a_failed_start(
    tmp_path: Path, clones: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    st, cwds = _drive(tmp_path / "runs", ["kuhyx/x", "kuhyx/y"], monkeypatch)
    assert (st.stage, cwds) == ("failed", [])
    assert "no clone of kuhyx/x" in str(st.error)


def test_a_reopened_card_gets_its_trees_back(
    tmp_path: Path, clones: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading

    from todoimpl.board import state as store

    st = RunState(CARD, "term", extra={manytrees.KEY: ["kuhyx/one", "kuhyx/two"]})
    store.save(tmp_path / CARD, st)
    monkeypatch.setattr(reopen, "can", lambda _st: True)
    monkeypatch.setattr(reopen.reap, "settle", lambda _card: None)
    sched = SimpleNamespace(root=tmp_path, _cv=threading.Lock(), save=lambda _card, _st: None)
    assert reopen.back(sched, CARD)  # type: ignore[arg-type]
    assert (tmp_path / CARD / "wt-two" / "README.md").is_file()


def test_two_repos_with_one_name_get_two_folders(tmp_path: Path) -> None:
    found = manytrees.paths(["kuhyx/a", "other/a"], tmp_path, "c-0")
    assert [p.name for p in found.values()] == ["wt-a", "wt-other-a"]


def test_the_note_keeps_one_card_whatever_headings_he_wrote() -> None:
    body = manyrepo.with_repos("x\n## a\n```\n## b\n```", ["kuhyx/a", "kuhyx/b"])
    assert manyrepo.repos_of(body) == ("kuhyx/a", "kuhyx/b")
    assert manyrepo.without(body) == "x\n### a\n```\n## b\n```"
    assert manyrepo.repos_of("text\n## part\nRepos: a/b, c/d") == ()
    assert manyrepo.repos_of("Repos: kuhyx/a") == ()
