"""T2674: Ship never commits a session's stage files (plan.md, live_check.md) written at the worktree's root.

a0aa663f-18 (dufs-cloud) stopped on "Unresolved conflicts": free sessions had written plan.md and
live_check.md in the repo as well as the run dir, `add --all` shipped them to origin, and the next child's
rebase conflicted on them.
"""

from dataclasses import replace
from pathlib import Path

from runnerfakes import Env, FakeClient, make_repo, sh, task
from todoimpl.runner import ship, worktree


def _setup(world: Env) -> tuple[Path, worktree.Worktree, Path]:
    repo = make_repo(world)
    wt = worktree.add(repo, world.root, "abcd1234-0")
    return repo, wt, world.tmp / "remotes" / "demo.git"


def _plan(repo: Path, wt: worktree.Worktree, world: Env) -> ship.ShipPlan:
    item = FakeClient({"abcd1234": task()}).item("abcd1234")
    return ship.ShipPlan(
        repo, wt.path, wt.branch, item, [], world.root / "abcd1234-0", 10, base_sha=wt.base_sha
    )


def _files(remote: Path) -> set[str]:
    return set(sh(remote, "git", "ls-tree", "--name-only", "main").split())


def test_t2674_new_stage_files_at_the_root_are_left_out_of_the_commit(world: Env) -> None:
    repo, wt, remote = _setup(world)
    (wt.path / "fix.txt").write_text("fix\n", encoding="utf-8")
    (wt.path / "plan.md").write_text("## Plan\n", encoding="utf-8")
    (wt.path / "live_check.md").write_text("C1 PASS\n", encoding="utf-8")
    sh(wt.path, "git", "add", "plan.md")
    sh(wt.path, "git", "commit", "-q", "-m", "session commits its plan")
    ship.ship(_plan(repo, wt, world), FakeClient({"abcd1234": task()}), lambda: 1.0)
    files = _files(remote)
    assert "fix.txt" in files
    assert "plan.md" not in files
    assert "live_check.md" not in files


def test_t2674_origins_plan_md_stays_and_the_rebase_does_not_conflict_on_it(world: Env) -> None:
    repo, wt, remote = _setup(world)
    (repo / "plan.md").write_text("junk from an older ship\n", encoding="utf-8")
    sh(repo, "git", "add", "plan.md")
    sh(repo, "git", "commit", "-q", "-m", "an older child's ship")
    sh(repo, "git", "push", "-q", "origin", "HEAD:main")
    (wt.path / "plan.md").write_text("the session's own plan\n", encoding="utf-8")
    (wt.path / "fix.txt").write_text("fix\n", encoding="utf-8")
    ship.ship(_plan(repo, wt, world), FakeClient({"abcd1234": task()}), lambda: 1.0)
    assert sh(remote, "git", "show", "main:plan.md") == "junk from an older ship\n"
    assert sh(remote, "git", "show", "main:fix.txt") == "fix\n"


def test_t2674_a_tracked_plan_md_the_session_edited_is_put_back(world: Env) -> None:
    repo, wt, remote = _setup(world)
    (repo / "plan.md").write_text("origin's\n", encoding="utf-8")
    sh(repo, "git", "add", "plan.md")
    sh(repo, "git", "commit", "-q", "-m", "an older child's ship")
    sh(repo, "git", "push", "-q", "origin", "HEAD:main")
    sh(wt.path, "git", "pull", "-q", "--rebase", "origin", "main")
    (wt.path / "plan.md").write_text("the session's own plan\n", encoding="utf-8")
    (wt.path / "fix.txt").write_text("fix\n", encoding="utf-8")
    ship.ship(_plan(repo, wt, world), FakeClient({"abcd1234": task()}), lambda: 1.0)
    assert sh(remote, "git", "show", "main:plan.md") == "origin's\n"
    assert sh(remote, "git", "show", "main:fix.txt") == "fix\n"


def test_t2674_an_item_that_names_plan_md_ships_it(world: Env) -> None:
    repo, wt, remote = _setup(world)
    (wt.path / "plan.md").write_text("## Roadmap\n", encoding="utf-8")
    plan = _plan(repo, wt, world)
    plan = replace(plan, item=replace(plan.item, body="Write plan.md with the roadmap"))
    ship.ship(plan, FakeClient({"abcd1234": task()}), lambda: 1.0)
    assert "plan.md" in _files(remote)
