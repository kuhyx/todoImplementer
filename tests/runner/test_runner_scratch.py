"""A day after a run came to rest, what its sessions left under other names goes too (`scratch.py`)."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from runnerfakes import Env, make_repo, sh
from todoimpl.board import state as store
from todoimpl.runner import reap, scratch, sweep


@pytest.fixture(autouse=True)
def _alone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reap, "live_cwds", list)
    monkeypatch.setattr(scratch, "BIG", 1000)


def rested(world: Env, days: float = 4, at: str = "abcd1234-0", stage: str = "shipped") -> Path:
    run = world.root / at
    run.mkdir(parents=True)
    store.save(run, store.RunState(task_id=run.name, stage=stage, updated=time.time() - days * 86400))
    return run


def clone(repo: Path, to: Path) -> Path:
    to.parent.mkdir(parents=True, exist_ok=True)
    url = sh(repo, "git", "remote", "get-url", "origin").strip()
    sh(repo, "git", "clone", "-q", url, str(to))
    return to


def big(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * 9000)
    return path


def test_clones_worktrees_and_big_scratch_go_and_the_record_stays(world: Env) -> None:
    repo, run = make_repo(world), rested(world)
    clone(repo, run / "r" / "app")
    sh(repo, "git", "worktree", "add", "-q", "--detach", str(run / "f" / "deep" / "app"), "origin/main")
    big(run / "work" / "cache" / "blob")
    shot = big(run / "shots" / "a.png")
    rep = reap.clean(run, apply=True)
    assert not (run / "r" / "app").exists()
    assert not (run / "f" / "deep" / "app").exists()
    assert not (run / "work").exists()
    assert shot.exists()
    assert (run / "state.json").exists()
    assert rep.skipped == []


def test_a_dry_run_and_a_fresh_run_lose_nothing(world: Env) -> None:
    old, new = rested(world), rested(world, days=0.5, at="abcd1234-1")
    a, b = big(old / "work" / "blob"), big(new / "work" / "blob")
    assert reap.clean(old, apply=False).payload == [str(old / "work")]
    assert reap.clean(new, apply=True).payload == []
    assert a.exists()
    assert b.exists()


@pytest.mark.parametrize("how", ["dirty", "commit", "stash"])
def test_a_clone_with_work_of_its_own_stays_and_loses_only_build_output(world: Env, how: str) -> None:
    run = rested(world)
    mine = clone(make_repo(world), run / "r" / "app")
    (mine / ".git" / "info").mkdir(exist_ok=True)
    (mine / ".git" / "info" / "exclude").write_text("node_modules\n", encoding="utf-8")
    big(mine / "node_modules" / "blob")
    big(run / "r" / "other" / "blob")
    (mine / "work.txt").write_text("work\n", encoding="utf-8")
    if how != "dirty":
        sh(mine, "git", "add", "-A")
        sh(mine, "git", *(["commit", "-q", "-m", "w"] if how == "commit" else ["stash", "-q"]))
    rep = reap.clean(run, apply=True)
    assert len(rep.skipped) == 1
    assert (mine / ".git").is_dir()
    assert (mine / "work.txt").exists() == (how != "stash")
    assert not (mine / "node_modules").exists()
    assert not (run / "r" / "other").exists()


def test_a_tag_that_came_with_the_clone_is_no_work_and_a_local_one_is(world: Env) -> None:
    # live 2026-12-30: tag v02 of cleanup-plate is on no branch; five clean clones of 1 GB each stayed for it
    repo, run = make_repo(world), rested(world)
    sh(repo, "git", "checkout", "-q", "--detach")
    sh(repo, "git", "commit", "-q", "--allow-empty", "-m", "side")
    sh(repo, "git", "tag", "v02")
    sh(repo, "git", "push", "-q", "origin", "v02")
    theirs, mine = clone(repo, run / "r" / "theirs"), clone(repo, run / "r" / "mine")
    sh(mine, "git", "commit", "-q", "--allow-empty", "-m", "w")
    sh(mine, "git", "tag", "own")
    sh(mine, "git", "reset", "-q", "--hard", "HEAD~1")
    assert reap.clean(run, apply=True).skipped == [f"{mine}: commits no remote has"]
    assert not theirs.exists()


def test_packages_and_raw_frames_go_and_what_kuhy_sent_stays(world: Env) -> None:
    run = rested(world)
    gone = [big(run / at) for at in ("evidence/c4/f1.raw", "apk/app.apk", "app-abc.apk")]
    stay = [big(run / at) for at in ("evidence/c4/f1.png", "inbox/his.apk", "attachments/his.raw", "note.txt")]
    assert len(reap.clean(run, apply=False).payload) == len(gone)
    assert all(path.exists() for path in gone)
    reap.clean(run, apply=True)
    assert not any(path.exists() for path in gone)
    assert all(path.exists() for path in stay)


def test_a_worktree_whose_commits_are_on_no_branch_stays(world: Env) -> None:
    repo, run = make_repo(world), rested(world)
    wt = run / "wt-x"
    sh(repo, "git", "worktree", "add", "-q", "--detach", str(wt), "origin/main")
    (wt / "work.txt").write_text("work\n", encoding="utf-8")
    sh(wt, "git", "add", "-A")
    sh(wt, "git", "commit", "-q", "-m", "work")
    assert reap.clean(run, apply=True).skipped == [f"{wt}: commits on no branch"]
    assert wt.exists()


def test_a_read_only_cache_goes(tmp_path: Path) -> None:
    blob = big(tmp_path / "mod" / "pkg" / "blob")
    blob.parent.chmod(0o500)
    scratch.remove(tmp_path / "mod")
    assert not (tmp_path / "mod").exists()


def test_the_sweep_cleans_an_umbrellas_resting_child_and_leaves_a_live_one(world: Env) -> None:
    rested(world, stage="implement")
    done = rested(world, at="abcd1234-0/children/abcd1234-1")
    live = rested(world, at="abcd1234-0/children/abcd1234-2", stage="implement")
    big(done / "work" / "blob")
    big(live / "work" / "blob")
    assert sweep.main(["--apply", "--root", str(world.root)]) == 0
    assert not (done / "work").exists()
    assert (live / "work").exists()


def aged(tree: Path, days: float) -> None:
    index = sh(tree, "git", "rev-parse", "--path-format=absolute", "--git-path", "index").strip()
    when = time.time() - days * 86400
    for path in (Path(index), *tree.iterdir(), tree):
        os.utime(path, (when, when))


def night_tree(world: Env, repo: Path, name: str, days: float) -> Path:
    tree = world.root / "nolimit" / name
    sh(repo, "git", "worktree", "add", "-q", "--detach", str(tree), "origin/main")
    (tree / ".gitignore").write_text("build/\n", encoding="utf-8")
    big(tree / "app" / "build" / "blob")
    big(tree / "app" / "target" / "not-ignored")
    aged(tree, days)
    return tree


def test_a_night_runs_worktree_loses_its_build_output_after_its_rest(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = make_repo(world)
    old, new, busy = (night_tree(world, repo, name, days) for name, days in (("a", 4), ("b", 0.5), ("c", 4)))
    monkeypatch.setattr(reap, "live_cwds", lambda: [busy / "app"])
    assert sweep.main(["--root", str(world.root)]) == 0
    assert (old / "app" / "build").exists()
    assert sweep.main(["--root", str(world.root), "--apply"]) == 0
    assert not (old / "app" / "build").exists()
    assert (old / "app" / "target" / "not-ignored").exists()
    assert (new / "app" / "build").exists()
    assert (busy / "app" / "build").exists()


def test_the_night_worktrees_wait_when_the_budget_is_spent(world: Env) -> None:
    tree = night_tree(world, make_repo(world), "a", 4)
    ticks = iter([0.0, 99.0, 99.0])
    assert sweep.main(["--root", str(world.root), "--apply"], clock=lambda: next(ticks)) == sweep.AGAIN
    assert (tree / "app" / "build").exists()


def test_a_worktree_whose_repo_is_gone_loses_only_what_it_ignores(world: Env) -> None:
    wt = rested(world) / "wt"
    (wt / "src" / "build").mkdir(parents=True)
    (wt / "src" / "build" / "tracked.py").write_text("x", encoding="utf-8")
    (wt / ".git").write_text("gitdir: /nowhere/.git/worktrees/wt\n", encoding="utf-8")
    (wt / ".gitignore").write_text("/target/\n", encoding="utf-8")
    big(wt / "target" / "blob")
    rep = reap.clean(wt.parent, apply=True)
    assert not (wt / "target").exists()
    assert (wt / "src" / "build" / "tracked.py").exists()
    assert rep.skipped == [f"{wt}: no repo owns it"]
