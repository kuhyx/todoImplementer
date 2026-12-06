"""T2672: work the session pushed long ago is checked on origin's tree, not on the worktree's stale HEAD.

Live (2026-12-06): 04ad52f9-66 (phone-focus-mode) pushed c2fcdb1 on 11-29. Its worktree stayed there while
origin moved 15 commits on, one of them bumping the Flutter pin and kuhy_credit. Every Retry's Ship took the
T1964 path (the session landed its own work) and ran pre-commit on the 11-29 tree, which named the very pins
origin had already bumped: "Checks went red after the rebase on origin/main: pre-commit", 3x in two minutes.
"""

from pathlib import Path

import pytest
from runnerfakes import CLAUDE_MD, Env, FakeClient, make_repo, sh, task
from todoimpl.runner import ship, worktree
from todoimpl.runner.files import NeedsYouError

CARD = "abcd1234-0"
PIN = "pin.txt"
GREEN = [("pre-commit", f"grep -qx new {PIN}")]


def _landed_then_origin_moved(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, worktree.Worktree, str]:
    """Push the session's work, then bump the pin on origin; return (repo, wt, session head)."""
    monkeypatch.setenv("DEPLOY_LOG", str(world.tmp / "deploys"))
    repo = make_repo(world, files={"README.md": "demo\n", "CLAUDE.md": CLAUDE_MD, PIN: "old\n"})
    wt = worktree.add(repo, world.root, CARD)
    (wt.path / "hello.txt").write_text("hi\n", encoding="utf-8")
    sh(wt.path, "git", "add", "hello.txt")
    sh(wt.path, "git", "commit", "-q", "-m", "session work")
    sh(wt.path, "git", "push", "-q", "origin", "HEAD:main")
    head = sh(wt.path, "git", "rev-parse", "HEAD").strip()
    sh(repo, "git", "pull", "-q", "--ff-only")
    (repo / PIN).write_text("new\n", encoding="utf-8")
    sh(repo, "git", "commit", "-qam", "bump the pin")
    sh(repo, "git", "push", "-q", "origin", "HEAD:main")
    return repo, wt, head


def _plan(world: Env, repo: Path, wt: worktree.Worktree, checks: list[tuple[str, str]]) -> ship.ShipPlan:
    item = FakeClient({"abcd1234": task()}).item("abcd1234")
    return ship.ShipPlan(repo, wt.path, wt.branch, item, checks, world.root / CARD, 10, base_sha=wt.base_sha)


def test_t2672_the_checks_see_what_origin_fixed_since_the_session_pushed(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, wt, head = _landed_then_origin_moved(world, monkeypatch)
    client = FakeClient({"abcd1234": task()})
    info = ship.ship(_plan(world, repo, wt, GREEN), client, lambda: 4.0)
    assert info["commit"] == head  # the session's own commit is what shipped
    lines = client.closed[0][1].splitlines()
    assert lines[0] == f"Pushed by the session: {head[:7]}."
    assert any(line.startswith("pre-commit `") and "exit 0" in line for line in lines)


def test_t2672_a_red_on_origins_tree_still_stops_the_ship(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, wt, _ = _landed_then_origin_moved(world, monkeypatch)
    with pytest.raises(NeedsYouError, match="Checks went red after the rebase on origin/main: pre-commit"):
        ship.ship(
            _plan(world, repo, wt, [("pre-commit", f"grep -qx old {PIN}")]), FakeClient({}), lambda: 1.0
        )
