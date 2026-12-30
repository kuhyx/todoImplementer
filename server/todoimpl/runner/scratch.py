"""Free what a rested run's sessions left beside its worktrees (`reap.clean` calls it, DOCS-landing.md).

Sessions make clones, worktrees, venvs and build output under names of their own (`r/`, `work/lscache3/`,
`scratch/`), up to 42 GB in one run. `REST_DAYS` after the run came to rest:

- each worktree and clone at any depth to `DEPTH` goes, if it holds no work that exists nowhere else;
- build output (`BUILT`) goes, in a git tree only where git ignores it;
- a dir of the session that is still bigger than `BIG` goes, all but the git trees that had to stay.

What the board or kuhy reads (`KEEP`) and every file at the top of the run dir stay.
"""

from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .worktree import GitError, git

if TYPE_CHECKING:
    from collections.abc import Callable, Container, Iterator

REST_DAYS = 3.0
DEPTH = 5
BIG = 100 * 2**20
KEEP = frozenset(
    {"shots", "logs", "evidence", "inbox", "attachments", "children", "deploy", "handoff", "gate", "research"}
    | {"brief", "pi-sessions", "apk"}
)
BUILT = frozenset(
    {"node_modules", ".dart_tool", "build", "target", ".gradle", "__pycache__", ".godot", ".venv"}
    | {".mypy_cache", ".pytest_cache", ".ruff_cache"}
)


def trees(top: Path, depth: int = DEPTH) -> Iterator[Path]:
    """Yield `top` or the git trees under it (a dir with `.git`), not the ones inside another tree."""
    if (top / ".git").exists():
        yield top
        return
    if depth <= 0:
        return
    for sub in _dirs(top):
        if sub.name not in BUILT:
            yield from trees(sub, depth - 1)


def why_kept(clone: Path, run: Path) -> str:
    """Return why a clone holds work that may exist nowhere else, "" when all of it is on a remote."""
    if git(clone, "status", "--porcelain").stdout.strip():
        return "uncommitted changes"
    if git(clone, "stash", "list", check=False).stdout.strip():
        return "a stash"
    if git(clone, "worktree", "list", "--porcelain").stdout.count("worktree ") > 1:
        return "it has worktrees"
    if git(clone, "rev-list", "-n1", "--all", "--not", "--remotes").stdout.strip():
        return "commits no remote has"
    url = git(clone, "remote", "get-url", "origin", check=False).stdout.strip()
    if not url or Path(url.removeprefix("file://")).is_relative_to(run):
        return "no remote outside the run"
    return ""


def clean(
    run: Path,
    *,
    apply: bool,
    worktree: Callable[[Path], None],
    ok: Callable[[], bool],
    gone: Container[str] = (),
) -> tuple[list[str], list[str], bool]:
    """Clean the session's own dirs of `run`: (removed, skipped with the reason, False when `ok` said stop).

    `gone` names what the caller removed already: a dry run still finds it on disk.
    """
    removed: list[str] = []
    skipped: list[str] = []
    for top in _dirs(run):
        if top.name in KEEP or str(top) in gone:
            continue
        for tree in list(trees(top)):
            if not ok():
                return removed, skipped, False
            if (tree / ".git").is_file():
                if not tree.name.startswith("wt") or tree.parent != run:  # `reap.clean` took the others
                    worktree(tree)
                continue
            try:
                why = why_kept(tree, run)
            except GitError as exc:
                why = str(exc)
            if why:
                skipped.append(f"{tree}: {why}")
            else:
                removed.append(str(tree))
                if apply:
                    remove(tree)
        if not ok():
            return removed, skipped, False
        for path in list(_built(top)):
            removed.append(str(path))
            if apply:
                remove(path)
        if top.exists() and _over(top, BIG):
            stay = list(trees(top))
            if stay != [top]:
                removed.append(f"{top}{' (its git trees stay)' if stay else ''}")
                if apply:
                    _all_but(top, stay)
    return removed, skipped, True


def remove(path: Path) -> None:
    """Delete a tree, a read-only dir (Go's module cache) too."""

    def unlock(func: Callable[..., Any], name: str, _exc: BaseException) -> None:
        try:
            for one in (Path(name).parent, Path(name)):
                if not one.is_symlink() and one.is_dir():
                    one.chmod(one.stat().st_mode | stat.S_IRWXU)
            if func in {os.unlink, os.rmdir}:
                func(name)
            else:
                shutil.rmtree(name, ignore_errors=True)
        except OSError:
            return

    shutil.rmtree(path, onexc=unlock)


def _dirs(path: Path) -> list[Path]:
    try:
        return sorted(p for p in path.iterdir() if p.is_dir() and not p.is_symlink())
    except OSError:
        return []


def _built(top: Path, tree: Path | None = None) -> Iterator[Path]:
    """Yield the build output under `top`; in a git tree only what that tree ignores."""
    if (top / ".git").exists():
        tree = top
    for sub in _dirs(top):
        if sub.name == ".git":
            continue
        if (sub.name in BUILT or (sub / "pyvenv.cfg").is_file()) and (
            tree is None or git(tree, "check-ignore", "-q", str(sub), check=False).returncode == 0
        ):
            yield sub
        else:
            yield from _built(sub, tree)


def _over(top: Path, limit: int) -> bool:
    total = 0
    for base, _, names in os.walk(top):
        for name in names:
            try:
                total += os.lstat(f"{base}/{name}").st_blocks * 512
            except OSError:
                continue
        if total > limit:
            return True
    return False


def _all_but(top: Path, stay: list[Path]) -> None:
    if top in stay:
        return
    if not any(top in one.parents for one in stay):
        remove(top)
        return
    for sub in list(top.iterdir()):
        if sub.is_dir() and not sub.is_symlink():
            _all_but(sub, stay)
        else:
            sub.unlink(missing_ok=True)
