"""Which members have a live run: a merge never closes a note that a session is working on."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from todoimpl.board.parse import StateError
from todoimpl.board.parts import told
from todoimpl.board.state import load, load_runs, run_dir
from todoimpl.board.status import CYCLE_ENDS
from todoimpl.repotask import files

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Iterator
    from pathlib import Path

# Resting stages (DOCS-spec.md) plus shipped: a run in any other stage still owns a session or a worktree.
QUIET = frozenset({"spec_wait", "failed", "paused_limit", "cancelled", "shipped"})


def live_reason(root: Path, ids: Iterable[str]) -> str | None:
    """Return why the first member with a live run blocks the merge, or None when all are quiet."""
    for card_id in ids:
        try:
            run = load(run_dir(root, card_id))
        except StateError:
            return f"{card_id}: its run state is unreadable"
        if run is not None and run.stage not in QUIET:
            return f"{card_id} has a live run ({run.stage})"
    return None


def merge_reason(root: Path, ids: Iterable[str]) -> str | None:
    """Return why a merge must wait: a member's own live run, or a repo card's run that holds the member.

    A repo has one run, under the repo card's id, not its parts' (DOCS-repotask.md), so `live_reason` cannot
    see it. Live 2026-12-26: two notes in work were merged and a third session was given both again. Folding
    tickets keeps `live_reason`: it takes parts out of repo cards that rest or wait (errors/onefold.py).
    """
    members = list(ids)
    if (why := live_reason(root, members)) is not None:
        return why
    return next((why for card, held in _held(root) for why in _in_work(card, held, members)), None)


def _held(root: Path) -> Iterator[tuple[str, Collection[str]]]:
    """Yield every working repo card with the keys of the parts its run was given."""
    try:
        with os.scandir(root) as found:
            names = sorted(entry.name for entry in found if entry.is_dir())  # merge.json lies there too
    except FileNotFoundError:
        names = []
    for card, run in load_runs(root, names).items():
        if run.stage in QUIET or run.stage in CYCLE_ENDS or not run.extra.get("repotask"):
            continue
        keys = told(run)
        yield card, files.known(run_dir(root, card)) if keys is None else keys


def _in_work(card: str, held: Collection[str], members: list[str]) -> Iterator[str]:
    return (f"{member} is in work on card {card}" for member in members if member in held)
