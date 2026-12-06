"""T2671: a deploy whose pull meets kuhy's diverged checkout rebases it onto origin and deploys again.

Live (2026-12-05): ~/src/draft-studio held kuhy's unpushed "Add the MIT license" while origin moved 4 commits
on; `git pull --ff-only` failed "Diverging branches can't be fast-forwarded" in a0aa663f-12 and -15.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from runnerfakes import Env, make_repo, sh
from schedfakes import CARD
from todoimpl.runner import deploy, deploydiverge, worktree

if TYPE_CHECKING:
    from pathlib import Path

TAIL = (
    "hint: Diverging branches can't be fast-forwarded, you need to either:\n"
    "fatal: Not possible to fast-forward"
)


def _out(cwd: Path, *args: str) -> str:
    return sh(cwd, *args).strip()


def _commit(cwd: Path, name: str, text: str | None = None) -> None:
    (cwd / name).write_text(text or name, encoding="utf-8")
    sh(cwd, "git", "add", name)
    sh(cwd, "git", "commit", "-q", "-m", name)


def _diverged(world: Env) -> tuple[Path, Path]:
    """Return (worktree whose commit is on origin, kuhy's checkout one own commit ahead and one behind)."""
    checkout = make_repo(world, files={"base.txt": "base\n"})
    wt = worktree.add(checkout, world.root, CARD).path
    _commit(wt, "upstream.txt")
    sh(wt, "git", "push", "-q", "origin", "HEAD:main")
    _commit(checkout, "LICENSE")  # kuhy's own, never pushed
    return wt, checkout


def test_t2671_the_pulls_refusal_reads_as_diverged() -> None:
    assert deploydiverge.diverged(TAIL)
    assert not deploydiverge.diverged("error: Your local changes would be overwritten by merge")


def test_t2671_a_clean_diverged_checkout_is_rebased_keeping_kuhys_commit_unpushed(world: Env) -> None:
    _, checkout = _diverged(world)
    note = deploydiverge.heal(checkout)
    assert note is not None
    assert "1 local commit(s) rebased onto origin/main" in note
    assert _out(checkout, "git", "rev-list", "--count", "HEAD..origin/main") == "0"
    assert _out(checkout, "git", "log", "-1", "--format=%s") == "LICENSE"
    assert _out(checkout, "git", "rev-list", "--count", "origin/main..HEAD") == "1"


def test_t2671_a_dirty_checkout_is_left_as_it_was(world: Env) -> None:
    _, checkout = _diverged(world)
    (checkout / "base.txt").write_text("kuhy's edit\n", encoding="utf-8")
    head = sh(checkout, "git", "rev-parse", "HEAD")
    assert deploydiverge.heal(checkout) is None
    assert sh(checkout, "git", "rev-parse", "HEAD") == head
    assert (checkout / "base.txt").read_text(encoding="utf-8") == "kuhy's edit\n"


def test_t2671_a_conflicting_rebase_is_aborted(world: Env) -> None:
    _, checkout = _diverged(world)
    _commit(checkout, "upstream.txt", "clash")
    head = sh(checkout, "git", "rev-parse", "HEAD")
    assert deploydiverge.heal(checkout) is None
    assert sh(checkout, "git", "rev-parse", "HEAD") == head
    assert sh(checkout, "git", "status", "--porcelain") == ""
    assert not (checkout / ".git" / "rebase-merge").exists()


def test_t2671_the_deploy_rebases_and_runs_again(world: Env) -> None:
    wt, checkout = _diverged(world)
    result = deploy.run(wt, world.root / CARD, CARD, "kuhyx/demo", f"git -C {checkout} pull --ff-only")
    assert result.passed
    assert _out(checkout, "git", "rev-list", "--count", "HEAD..origin/main") == "0"
    assert _out(checkout, "git", "log", "-1", "--format=%s") == "LICENSE"


def test_t2671_a_conflict_still_fails_the_deploy(world: Env) -> None:
    wt, checkout = _diverged(world)
    _commit(checkout, "upstream.txt", "clash")
    with pytest.raises(deploy.DeployFailedError):
        deploy.run(wt, world.root / CARD, CARD, "kuhyx/demo", f"git -C {checkout} pull --ff-only")
