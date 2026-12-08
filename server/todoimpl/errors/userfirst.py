"""kuhy's own tasks go first: what the automatic note waits for (kuhy, 2026-12-08, T2687).

kuhy: automatic tasks "should ALWAYS be done AFTER user created tasks are done", and "IF automatic task fixes a
repo which also has a MANUAL TASK REQUESTED BY USER, the MANUAL TASK ... should be DONE FIRST, and then
committed, pushed and deployed and finished BEFORE ANY AUTOMATIC TASK gets done". A task of his that waits on
him (Needs you) holds nothing back ("if it needs me it should not block it").

The errors loop writes `<run root>/user-first.json` every tick (`write`):

- `busy`: one of kuhy's runs works, is queued or paused for a limit (an umbrella of his: one of its
  children does). No child of the automatic note starts then.
- `repos`: every repo with an open task of kuhy's (a part of a repo card, a child of his umbrella, a plain
  note) that does not wait on him. No automatic child of such a repo starts until that task is done.

A card of his in Needs you (failed, a question, a spec to answer) counts for neither: it waits on kuhy, and
"if it needs me it should not block it".

The automatic note's drive reads it (`blocked`) before it claims a child (`umbrella/run.py`). A file nobody
wrote yet, or an old one (`STALE`), blocks nothing: the board never stops for a missing tick.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Final

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.board.status import CLOSED
from todoimpl.repotask import lane
from todoimpl.runner.files import read_json, write_json
from todoimpl.umbrella import note

from .idle import BUSY

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from todoimpl.board.state import RunState
    from todoimpl.service.cards import CardTask

FILE: Final = "user-first.json"
STALE: Final = 600.0  # seconds: a file older than this (the loop stopped) holds nothing back


def _working(run: RunState | None) -> bool:
    return run is not None and run.stage in BUSY and run.error is None and run.last_tag not in ("Q", "A")


def _busy(root: Path, card: str) -> bool:
    """Say whether kuhy's card works now: its run, or for an umbrella one of its children's runs."""
    run_dir = store.run_dir(root, card)
    try:
        run = store.load(run_dir)
        kids = run_dir / "children"
        if run is not None and kids.is_dir():
            return run.stage in BUSY and any(_working(store.load(d)) for d in kids.iterdir() if d.is_dir())
    except (StateError, OSError):
        return False
    return _working(run)


def _needs_kuhy(root: Path, card: str) -> bool:
    """Say whether kuhy's card rests in Needs you: its run failed, asks him something or waits for a spec."""
    try:
        run = store.load(store.run_dir(root, card))
    except StateError:
        return False
    if run is None or run.stage == "paused_retry":
        return False
    return run.stage in ("failed", "spec_wait") or run.error is not None or run.last_tag in ("Q", "A")


def _repos(card: CardTask) -> set[str]:
    """Return the repos kuhy's open work on this card touches."""
    if note.is_umbrella(card.body):
        return {k.repo for k in note.children(card.body) if not k.done and lane.of_text(k.text) == lane.KUHY}
    if card.parts:
        own = [p for p in card.parts if p.actionable and lane.of_text(p.body) == lane.KUHY]
        return {card.repo} if card.repo and own else set()
    return {card.repo} if card.repo and lane.of_text(card.body) == lane.KUHY else set()


def state(root: Path, cards: Sequence[CardTask]) -> dict[str, object]:
    """Return what kuhy's open tasks hold back: `busy` and `repos` (see the module text)."""
    busy, repos = False, set()
    for card in cards:
        if card.status in CLOSED:
            continue
        mine = _repos(card)
        if (mine or lane.of_card(card) == lane.KUHY) and _needs_kuhy(root, card.id):
            continue  # it waits on kuhy: it holds nothing back
        repos |= mine
        if (mine or lane.of_card(card) == lane.KUHY) and not busy:
            busy = _busy(root, card.id)
    return {"busy": busy, "repos": sorted(repos), "at": time.time()}


def write(root: Path, cards: Sequence[CardTask]) -> None:
    """Write `user-first.json` for the automatic note's drive."""
    write_json(root / FILE, state(root, cards))


def blocked(root: Path, repo: str, now: float | None = None) -> str | None:
    """Return why an automatic child of `repo` may not start now, None when it may."""
    data = read_json(root / FILE)
    now = time.time() if now is None else now
    if not isinstance(data, dict) or now - float(data.get("at") or 0) > STALE:
        return None
    if repo in (data.get("repos") or []):
        return f"kuhy's own task on {repo} goes first: it ships before any automatic one"
    if data.get("busy"):
        return "kuhy's own tasks run first: automatic ones wait until none works"
    return None
