"""Free what a rested run's sessions left beside its worktrees (`reap.clean` calls it, DOCS-landing.md).

Sessions make clones, worktrees, venvs and build output under names of their own (`r/`, `work/lscache3/`,
`scratch/`), up to 42 GB in one run. `REST_DAYS` after the run came to rest:

- each worktree and clone at any depth to `DEPTH` goes, if it holds no work that exists nowhere else;
- build output (`BUILT`) goes, in a git tree only where git ignores it;
- a dir of the session that is still bigger than `BIG` goes, all but the git trees that had to stay;
- built packages and raw screen dumps (`DUMPS`) go from every dir but kuhy's own files (`HIS`): 6 GB of
  `.raw` frames lay in one card's `evidence`, 4 GB of APKs in another's `apk`.

A night run keeps one worktree per repo (`nolimit/<repo>`) and starts from its commit again. It drops the build
output after each visit (`drop_output`): Flutter's test cache is a new 100 MB file per commit, never read again.
One that no night visited for `REST_DAYS` loses its installs too (`clean_area`).

What the board or kuhy reads (`KEEP`) and every file at the top of the run dir stay.
"""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .worktree import GitError, git

if TYPE_CHECKING:
    from collections.abc import Callable, Container, Iterable, Iterator

REST_DAYS = 1.0  # 3 days of closed cards were 65 GB (2026-12-30); a restarted card builds again anyway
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
HIS = frozenset({"inbox", "attachments", "children"})  # kuhy's files, and runs of their own
DUMPS = frozenset({".apk", ".aab", ".raw"})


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
    if _unpushed(clone) and _unpushed(clone, *_origin_tags(clone)):  # asks origin only when it has to
        return "commits no remote has"
    url = git(clone, "remote", "get-url", "origin", check=False).stdout.strip()
    if not url or Path(url.removeprefix("file://")).is_relative_to(run):
        return "no remote outside the run"
    return ""


def _unpushed(clone: Path, *known: str) -> bool:
    return bool(git(clone, "rev-list", "-n1", "--all", "--not", "--remotes", *known).stdout.strip())


def _origin_tags(clone: Path) -> list[str]:
    """Return the tags of `clone` that origin has too: a tag on no branch came with the clone, it is no work."""
    mine = git(clone, "for-each-ref", "--format=%(objectname) %(refname)", "refs/tags", check=False).stdout
    if not mine.strip():
        return []
    there = git(clone, "ls-remote", "--tags", "origin", check=False).stdout.replace("\t", " ").splitlines()
    return [line.split()[1] for line in mine.splitlines() if line in there]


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
    for path in list(_dumps(run)):
        removed.append(str(path))
        if apply:
            path.unlink(missing_ok=True)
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
            tree is None or _ignored(tree, sub)
        ):
            yield sub
        else:
            yield from _built(sub, tree)


def _dumps(top: Path) -> Iterator[Path]:
    """Yield the `DUMPS` files of a run: not kuhy's, and none in a git tree that had to stay."""
    for base, dirs, names in os.walk(top):
        here = Path(base)
        dirs[:] = [d for d in dirs if not (here / d / ".git").exists() and not (here == top and d in HIS)]
        yield from (here / name for name in names if Path(name).suffix in DUMPS)


def _ignored(tree: Path, path: Path) -> bool:
    asked = git(tree, "check-ignore", "-q", str(path), check=False).returncode
    if asked in {0, 1}:
        return asked == 0
    with tempfile.TemporaryDirectory() as empty:  # its repo is gone; its own .gitignore files still tell
        git(tree, "init", "-q", empty)
        look = ("--git-dir", f"{empty}/.git", "--work-tree", str(tree), "check-ignore", "-q", str(path))
        return git(tree, *look, check=False).returncode == 0


def drop_output(tree: Path) -> None:
    """Remove what builds and checks wrote in `tree`; its installs stay (hard links into the shared caches)."""
    for path in list(_built(tree)):
        if path.name != "node_modules" and not (path / "pyvenv.cfg").is_file():
            remove(path)


def clean_area(area: Path, *, apply: bool, live: Iterable[Path], ok: Callable[[], bool]) -> list[str]:
    """Remove the build output of each worktree in `area` that rested; return what went."""
    removed: list[str] = []
    before = time.time() - REST_DAYS * 86400
    busy = list(live)
    for tree in _dirs(area):
        if _touched(tree) > before or any(cwd.is_relative_to(tree) for cwd in busy):
            continue
        for path in list(_built(tree)):
            if not ok():
                return removed
            removed.append(str(path))
            if apply:
                remove(path)
    return removed


def _touched(tree: Path) -> float:
    """Return when git last wrote the tree's index, or something changed right in the tree."""
    index = git(tree, "rev-parse", "--path-format=absolute", "--git-path", "index", check=False).stdout.strip()
    paths = [tree, *tree.iterdir(), *([Path(index)] if index else [])]
    return max((path.lstat().st_mtime for path in paths if path.exists()), default=0.0)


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
