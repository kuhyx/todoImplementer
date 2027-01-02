"""Run the done_check and the repo's checks through capped.sh with a timeout; keep the tail as evidence."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import IO, TYPE_CHECKING

from . import buildlock, checks_guard, lanes, venvless
from .claude import kill_tree

if TYPE_CHECKING:
    from collections.abc import Mapping

DEPLOY_DIR = "deploy"  # the run-dir child a deploy writes to (deployhost): it is not a run of its own


def clean_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return the server's env without its own venv: `VIRTUAL_ENV` and the venv's `bin` on `PATH`.

    A target repo's pre-commit and tools must pick their own python, not the server's (T1836).
    """
    return {**venvless.strip(os.environ), **(extra or {})}


def capped() -> str:  # noqa: D103
    return os.environ.get("TODOIMPL_CAPPED") or str(Path.home() / ".claude" / "scripts" / "capped.sh")


def pool_env(run_dir: Path) -> dict[str, str]:
    """capped.sh pools scopes per CLAUDE_CODE_SESSION_ID: give each run's checks a pool of their own.

    Without it every run's checks shared one 4 GiB `capped-nosession` pool, and a sibling run's
    build filling it got this run's astro build OOM-killed mid pre-commit (exit -15, 2026-11-11).
    The machine-wide capped.slice backstop still bounds all runs together.
    """
    name = run_dir.parent.name if run_dir.name == DEPLOY_DIR else run_dir.name  # T2466: a deploy is the run's
    return {"CLAUDE_CODE_SESSION_ID": "todoimpl" + re.sub(r"[^A-Za-z0-9]", "", name)}


def run_capped(  # noqa: PLR0913 - guard and timing are keyword-only
    command: str,
    cwd: Path,
    timeout: float,
    out: IO[str] | int = subprocess.DEVNULL,
    env: Mapping[str, str] | None = None,
    *,
    guard: Path | None = None,
    timing: lanes.Timing | None = None,
) -> int | None:
    """`capped.sh bash -c command` in its own process group; None when it timed out (the tree is killed).

    `guard` is a run dir: the group is recorded there while it runs, so a later server can stop it (T1889).
    A build first waits for the machine-wide build lock (buildlock.py), a linter for the light slot
    (lanes.py), both outside the timeout; `timing` gets the lane and the queue and run seconds (T2185).
    """
    with lanes.admitted(command, cwd, guard.name if guard else "board", out, timing):
        proc = subprocess.Popen(  # noqa: S603 - argv list; the command is the note's own (trusted) done_check
            [capped(), "bash", "-c", command],
            cwd=cwd,
            env=clean_env({**(env or {}), buildlock.HELD_VAR: "1"}),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        if guard is not None:
            checks_guard.remember(guard, proc.pid)
        try:
            return proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_tree(proc, grace=1.0)
            return None
        finally:
            if guard is not None:
                checks_guard.forget(guard, proc.pid)
