"""The steps a repo runs before each runner commit: a CLAUDE.md `commit-prep` command lists them.

A pre-commit hook may refuse a change it cannot test inside 60 s until a pass stamp for the staged tree
exists: tutor's `pytest_changed.py` fails every `pyproject.toml` change in about a second with "no pass
stamp", so each bump commit went red (ticket e3dab91f, `nolimit-bump-commit`; first "`.venv/bin/python` not
found", as the bump runs before the gate builds `.venv`). Such a repo names a `commit-prep` command that
prints one command per line, each under 60 s. Before the runner's autofix and bump commits the tree is
staged (`git add -A`), the lister runs on that staged tree, then every printed line runs as its own
`commit-prep` step, in order; the commit follows only when all are green. A lister that prints nothing means
nothing to prepare. A repo without the bullet commits as before.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import steps

if TYPE_CHECKING:
    from collections.abc import Callable

    from .repos import Repo

BULLET = "commit-prep"
STAGE = "git add -A"
MAX_STEPS = 100


def ready(repo: Repo, run: Callable[[str, str, int, bool], steps.Step]) -> bool:
    """Stage the tree and run the repo's `commit-prep` steps via `run(name, command, keep, lists)`; True = commit.

    `run` files the tickets of a red or cut step (the caller's own step runner).
    """
    lister = repo.commands.get(BULLET)
    if lister is None:
        return True
    if not run("commit-stage", STAGE, steps.TAIL_LINES, False).passed:
        return False
    listed = run(BULLET, lister, MAX_STEPS, True)  # its stdout alone: a build queue note is no step
    if not listed.passed:
        return False
    commands = [line.strip() for line in listed.tail.splitlines() if line.strip()]
    return all(run(BULLET, command, steps.TAIL_LINES, False).passed for command in commands)
