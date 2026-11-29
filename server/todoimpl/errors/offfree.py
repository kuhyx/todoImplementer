"""A private repo's no-limit red is no free work: it goes on its repo's card, never on the one note (T2633).

The free models only ever run public repos (`freeok.public`), so a private child of the one no-limit note
(`onenote.py`) could only wait for the Claude plan there: kuhy saw herosi rest `paused_limit` for days on a
note meant for free models (2026-11-29). The errors loop files such a red as a part of the repo's card like
any ticket, `onenote.fold` never moves one in, and `evict` drops (`[-]`) each resting private child left on
the one note: its ticket then reads as closed by hand (`ticket.find` skips a dropped child) and is filed anew
on the repo's card.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.runner import freeok
from todoimpl.todo_mcp.model import TodoError
from todoimpl.umbrella import note
from todoimpl.umbrella.store import child_dir

from .onenote import is_one

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from todoimpl.service.cards import CardTask

    from .ports import Tasks

log = logging.getLogger("todoimpl.errors")
RESTING = frozenset({"paused_limit", "paused_retry", "failed", "cancelled", "spec_wait"})


def free_red(repo: str | None) -> bool:
    """Say whether a no-limit red of `repo` goes on the one note: only a public repo runs free."""
    return freeok.public(repo)


def _resting(root: Path, card: str, cid: str) -> bool:
    """Say whether the child runs no turn now (never started, waiting, failed): dropping it stops nothing."""
    try:
        st = store.load(child_dir(store.run_dir(root, card), cid))
    except StateError:
        return False
    return st is None or st.stage in RESTING


def _private(root: Path, card: CardTask, body: str) -> list[str]:
    kids = note.children(body, card.id.partition("-")[0])
    return [k.label for k in kids if not k.done and not free_red(k.repo) and _resting(root, card.id, k.cid)]


def evict(root: Path, cards: Sequence[CardTask], tasks: Tasks) -> int:
    """Drop the one note's resting private children; return how many. A todo error waits for the next tick."""
    for card in cards:
        if card.status in ("done", "abandoned") or not is_one(card.body):
            continue
        return _evict_from(root, card, tasks)
    return 0


def _evict_from(root: Path, card: CardTask, tasks: Tasks) -> int:
    try:
        labels = _private(root, card, tasks.get_task(card.item.note_id).body)
        if labels:
            tasks.edit_body(card.item.note_id, lambda body: _drop(body, labels))
            log.info("no-limit note %s: %d private children go to their repo cards", card.id, len(labels))
    except TodoError as exc:
        log.warning("private no-limit children of %s not moved: %s", card.id, exc)
        return 0
    return len(labels)


def _drop(body: str, labels: list[str]) -> str:
    for label in labels:
        body = note.tick(body, label, "-")
    return body
