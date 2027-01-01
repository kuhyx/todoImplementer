"""One worktree per repo for a card over several repos (90e6bbdc-0): `<root>/<card>/wt-<name>` on `todo/<card>`.

The session of such a card starts in its run dir, beside the trees (`term/driver.py`), and is told of each.
`runner/reap.py` frees them like any `wt*` worktree of a run.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import TYPE_CHECKING

from todoimpl.board import clone as clones

from . import worktree
from .files import NeedsYouError, worktree_path

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

KEY = "many_repos"  # the run's `extra`: the repos it has a tree of, so a reopened card gets them back
WORKERS = 8


@dataclass(frozen=True)
class Tree:
    """A repo of the card and its worktree, or why it has none."""

    repo: str
    path: Path
    error: str = ""


def paths(repos: Sequence[str], root: Path, card: str) -> dict[str, Path]:
    """Return where each repo's worktree goes; two repos with one name are told apart by their owner."""
    base, out = worktree_path(root, card), {}
    for repo in repos:
        owner, _, name = repo.rpartition("/")
        path = base.with_name(f"{base.name}-{name}")
        out[repo] = base.with_name(f"{base.name}-{owner}-{name}") if path in out.values() else path
    return out


def make(repos: Sequence[str], root: Path, card: str, *, body: str = "") -> list[Tree]:
    """Make each missing worktree, side by side; one that exists is left as the session had it.

    A repo that cannot be had (no clone, no network) does not stop the others: its `error` says why, and the
    session hears it. With no tree at all the card has nothing to work in: NeedsYouError.
    """
    public = clones.wants_public(body)

    def one(repo: str, path: Path) -> Tree:
        try:
            if not (path / ".git").exists():
                worktree.add(worktree.repo_dir(repo, clone=True, public=public), root, card, path=path)
        except (NeedsYouError, OSError) as exc:
            return Tree(repo, path, str(exc))
        return Tree(repo, path)

    where = paths(repos, root, card)
    with ThreadPoolExecutor(min(WORKERS, len(where) or 1)) as pool:
        trees = list(pool.map(one, where, where.values()))
    if trees and all(tree.error for tree in trees):
        raise NeedsYouError("No repo of this task has a worktree: " + "; ".join(t.error for t in trees))
    return trees


def told(trees: Sequence[Tree], card: str) -> str:
    """Return what the session hears: each repo with its worktree, and that the one task is about them all."""
    lines = [f"- {t.repo}: {f'no worktree ({t.error})' if t.error else t.path}" for t in trees]
    return "\n".join([
        f"This is ONE task over {len(trees)} repos that kuhy picked for it. It probably needs work in each of them:",
        *lines,
        f"Each worktree is on branch todo/{card}, cut from that repo's newest default branch. Work in these, not in "
        "the main checkouts, and read a repo's CLAUDE.md before you work in it. Check every repo on the list, also "
        "the ones that look done: change what the task needs there, test it, and commit and land each repo on its "
        "own by its own rules. If a repo has no worktree, try to make one yourself. Before you finish, go through "
        "the list again and say for each repo what you did, or why it needed nothing.",
    ])  # fmt: skip
