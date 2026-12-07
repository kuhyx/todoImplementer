"""Whether a run's worktree holds any work against its base commit (kuhy, 2026-12-07).

Card 3f9de200-0: a free implement turn only read files, ticked its part done and ended on `D:`; the live
check then found no code at all. The tick command and the live check ask here: commits, edits and new
files all count; files git ignores do not. A copy of the worktree's index is used, so its own index is never
touched and unchanged files are not hashed again. Any git failure answers None: the callers then let the
run go on as before (fail open), since a broken probe must never block real work.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from todoimpl.runner.files import read_json

TIMEOUT = 30


def _git(worktree: Path, args: list[str], env: dict[str, str] | None = None) -> str | None:
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["git", "-C", str(worktree), *args],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
            timeout=TIMEOUT,
            env=env,
        )
    except OSError, subprocess.TimeoutExpired:
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _tree(worktree: Path) -> str | None:
    """Return the tree the worktree would commit now (tracked edits and new files)."""
    index = _git(worktree, ["rev-parse", "--path-format=absolute", "--git-path", "index"])
    if index is None:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "index"
        if Path(index).is_file():
            shutil.copyfile(index, copy)
        env = {**os.environ, "GIT_INDEX_FILE": str(copy)}
        if _git(worktree, ["add", "-A"], env) is None:
            return None
        return _git(worktree, ["write-tree"], env)


def changed(worktree: Path, base: str) -> bool | None:
    """Say whether the worktree differs from `base`; None when git cannot tell."""
    if not worktree.is_dir():
        return None
    now, then = _tree(worktree), _git(worktree, ["rev-parse", f"{base}^{{tree}}"])
    if now is None or then is None:
        return None
    return now != then


def run_changed(run_dir: Path) -> bool | None:
    """Say whether the run's worktree holds work against its base (from its state.json); None when unknown."""
    state = read_json(run_dir / "state.json")
    if not isinstance(state, dict):
        return None
    worktree, base = state.get("worktree"), state.get("base_sha")
    if not isinstance(worktree, str) or not isinstance(base, str) or not base:
        return None
    return changed(Path(worktree), base)
