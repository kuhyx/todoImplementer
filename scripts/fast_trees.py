"""The trees a gate step passed on, and what a step reads (scripts/fast_affected.py imports this)."""

from __future__ import annotations

import fnmatch
import os
import subprocess
from pathlib import Path, PurePosixPath

HISTORY = "fast-history"  # under the common git dir: one file per step, the trees it passed on, newest last
KEEP = 200  # trees remembered per step
CANDIDATES = 30  # newest green trees tried as the baseline
STEP_INPUTS = {  # the gate steps a diff can skip: the files each reads
    "web-build": ("app/*", "scripts/build_page.sh", "Makefile"),
    "web-test": ("app/*", "contracts/*", "Makefile"),
    "md": ("*.md", "scripts/check_md_naming.sh", "Makefile"),
}


def git(repo: Path, *args: str, data: bytes | None = None) -> bytes:
    """Run git in `repo` and return its raw stdout."""
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["git", "-C", str(repo), *args],  # noqa: S607 - git from PATH, like every gate script
        check=True,
        capture_output=True,
        input=data,
    ).stdout


def common(repo: Path) -> Path:
    """Return the git dir every worktree of the repo shares."""
    return (repo / git(repo, "rev-parse", "--git-common-dir").decode().strip()).resolve()


def write(path: Path, text: str) -> None:
    """Replace `path` atomically (steps of two worktrees may write at once)."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text)
    tmp.replace(path)


# --- green trees ---------------------------------------------------------------------------------------------------


def remember(repo: Path, step: str, tree: str) -> None:
    """Add `tree` to the trees `step` passed on, for every worktree of the repo."""
    folder = common(repo) / HISTORY
    folder.mkdir(exist_ok=True)
    path = folder / step
    trees = [t for t in (path.read_text().split() if path.is_file() else []) if t != tree]
    write(path, "\n".join([*trees[-(KEEP - 1) :], tree]) + "\n")


def history(repo: Path, step: str) -> list[str]:
    """Return the trees `step` passed on, newest first."""
    path = common(repo) / HISTORY / step
    return list(reversed(path.read_text().split())) if path.is_file() else []


def _diff(repo: Path, old: str, new: str) -> list[str] | None:
    """Return the paths that differ between two trees, or None when `old` is gone from the object store."""
    try:
        out = git(repo, "diff-tree", "-r", "--no-renames", "--name-only", "-z", old, new)
    except subprocess.CalledProcessError:
        return None
    return [p for p in out.decode().split("\0") if p]


def nearest(repo: Path, trees: list[str], tree: str) -> tuple[str, list[str]] | None:
    """Return the tree of `trees` (newest first) that differs least from `tree`, with the paths that differ."""
    best: tuple[str, list[str]] | None = None
    for old in trees[:CANDIDATES]:
        diff = _diff(repo, old, tree)
        if diff is not None and (best is None or len(diff) < len(best[1])):
            best = (old, diff)
            if not diff:
                break
    return best


def skip(repo: Path, step: str, tree: str) -> bool:
    """Tell whether `step` passed on a tree that differs from `tree` in no file the step reads."""
    pats = STEP_INPUTS.get(step)
    found = nearest(repo, history(repo, step), tree)
    if found is None or pats is None:
        return False
    return not any(
        fnmatch.fnmatchcase(p, pat) or fnmatch.fnmatchcase(PurePosixPath(p).name, pat)
        for p in found[1]
        for pat in pats
    )
