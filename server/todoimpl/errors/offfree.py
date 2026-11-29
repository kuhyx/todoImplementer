"""Tickets on the wrong card leave it; an archived repo's tickets close (T2633, T2641).

kuhy's routes (`route.py`): a public repo's free-model work on the one free note, a private repo's errors on
the one private note (Haiku), every other public ticket on its repo's card (Sonnet), an archived repo's not
tracked at all. `onenote.fold` moves what it can while the source rests. What it cannot is dropped here:

- `evict` drops (`[-]`) each resting child an umbrella holds but should not: a private or archived child of
  the free note (herosi sat there `paused_limit` for days, 2026-11-29), a public one of the private note, and
  any ticket a Haiku merge put on a cross-repo umbrella (kuhy, 2026-11-30: dufs-cloud's heavy build on
  41a45bc0, kartka's reader waits on three umbrellas). `ticket.find` skips a dropped child, so the loop reads
  its ticket as gone and files it anew where its route says (an archived one is not filed). An umbrella left
  with no open child is closed once its run rests, the run retired like the fold's.
- `archived` closes every open ticket part of an archived repo's card (europe-county-map, sims3-clone).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.board.status import CLOSED, CYCLE_ENDS
from todoimpl.merge.live import QUIET, live_reason
from todoimpl.todo_mcp.items import split_items
from todoimpl.todo_mcp.model import TodoError
from todoimpl.umbrella import note
from todoimpl.umbrella.store import child_dir

from . import archive, onenote, route
from .marks import signatures

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from todoimpl.service.cards import CardTask

    from .ports import Retirer, Tasks

log = logging.getLogger("todoimpl.errors")
RESTING = frozenset({"paused_limit", "paused_retry", "failed", "cancelled", "spec_wait"})
GONE = "its tickets went where they belong (T2641): free models, Haiku or the repo's card"
ARCHIVED = "kuhyx stopped tracking errors of an archived repo (T2641)"


def _resting(root: Path, card: str, cid: str) -> bool:
    """Say whether the child runs no turn now (never started, waiting, failed): dropping it stops nothing."""
    try:
        st = store.load(child_dir(store.run_dir(root, card), cid))
    except StateError:
        return False
    return st is None or st.stage in RESTING


def _idle_drive(root: Path, card: str, retire: Retirer | None) -> bool:
    """Say whether an umbrella that ran drives no child now: its run rests, or no drive of it runs.

    Live 2026-11-30: four Haiku-merged umbrellas sat `paused_limit` while each child's state still read
    `implement`, the stage its turn stopped in: nothing ran them, yet the child check alone kept them.
    """
    try:
        run = store.load(store.run_dir(root, card))
    except StateError:
        return False
    if run is None:
        return False
    if run.stage in QUIET or run.stage in CYCLE_ENDS:
        return True
    return retire is not None and run.stage != "shipping" and not retire.driving(card)


def _misplaced(kind: onenote.Kind | None, kid: note.Child) -> bool:
    """Say whether an open child is a ticket that belongs on another card than this umbrella."""
    where = route.of_text(kid.repo, kid.text)
    return where is not None and (kind is None or where != kind.route)


def evict(root: Path, cards: Sequence[CardTask], tasks: Tasks, retire: Retirer | None = None) -> int:
    """Drop every umbrella's resting misplaced children; return how many. A todo error waits a tick."""
    dropped = 0
    for card in cards:
        if card.status in CLOSED or not note.is_umbrella(card.body):
            continue
        try:  # one card the todo app cannot answer for never holds the others back
            dropped += _evict_from(root, card, tasks, retire)
        except TodoError as exc:
            log.warning("misplaced tickets of %s not moved: %s", card.id, exc)
    return dropped


def _evict_from(root: Path, card: CardTask, tasks: Tasks, retire: Retirer | None) -> int:
    source = card.item.note_id
    body = tasks.get_task(source).body
    kind = onenote.kind_of(body)
    kids = note.children(body, card.id.partition("-")[0])
    idle = _idle_drive(root, card.id, retire)
    labels = [
        k.label
        for k in kids
        if not k.done and _misplaced(kind, k) and (idle or _resting(root, card.id, k.cid))
    ]
    if labels:
        body = tasks.edit_body(source, lambda text: _drop(text, labels))
        log.info("umbrella %s: %d tickets leave for their own cards (T2641)", card.id, len(labels))
    if kind is None:
        _close_if_empty(root, card, tasks, body, retire)
    return len(labels)


def _close_if_empty(root: Path, card: CardTask, tasks: Tasks, body: str, retire: Retirer | None) -> None:
    """Close an umbrella this module emptied (a dropped ticket child, nothing open) once its run rests."""
    kids = note.children(body)
    emptied = any(k.dropped and signatures(k.text) for k in kids)
    if not kids or not emptied or not all(k.done for k in kids) or not onenote.quiet(root, card.id, retire):
        return
    tasks.close_task(card.item.note_id, GONE)
    if retire is not None and store.run_dir(root, card.id).exists():
        retire.retire(card.id)
    log.info("umbrella %s closed: every ticket on it went to its own card", card.id)


def _drop(body: str, labels: list[str]) -> str:
    for label in labels:
        body = note.tick(body, label, "-")
    return body


def _card_rests(root: Path, card: str) -> bool:
    try:
        run = store.load(store.run_dir(root, card))
    except StateError:
        return False
    return run is None or run.stage in QUIET or run.stage in CYCLE_ENDS


def archived(root: Path, cards: Sequence[CardTask], tasks: Tasks) -> int:
    """Close the open ticket parts of archived repos' resting cards; return how many."""
    closed = 0
    for card in cards:
        if card.status in CLOSED or not card.parts or not archive.archived(card.repo):
            continue
        if not _card_rests(root, card.id):
            continue
        try:
            closed += _close_parts(root, card, tasks)
        except TodoError as exc:
            log.warning("archived %s: tickets not closed: %s", card.repo, exc)
    return closed


def _close_parts(root: Path, card: CardTask, tasks: Tasks) -> int:
    closed = 0
    for part in card.parts:
        if not (part.actionable and signatures(part.body)) or live_reason(root, [part.key]) is not None:
            continue
        items = split_items(tasks.get_task(part.note_id))
        item = items[part.index] if part.index < len(items) else None
        if item is None or item.title != part.title or item.status == "done":
            continue
        tasks.close_item(item, ARCHIVED)
        closed += 1
    if closed:
        log.info("archived %s: %d tickets closed", card.repo, closed)
    return closed
