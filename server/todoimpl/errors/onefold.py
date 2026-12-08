"""The fold of the one-notes (T2623, T2641): every open ticket of a kind outside its one note moves into it.

Split out of `onenote.py` (the note itself: its kinds, text, find and file); `onenote` re-exports `fold`,
`Ports`, `quiet` and `SchedulerRetire`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.board.status import CLOSED, CYCLE_ENDS
from todoimpl.merge.live import QUIET, live_reason
from todoimpl.todo_mcp.items import split_items
from todoimpl.todo_mcp.model import TodoError
from todoimpl.umbrella import note

from .marks import signatures
from .onenote import AUTO, Entry, Kind, create_umbrella, entry, file_all, held, kind_of

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from todoimpl.repotask.model import Part
    from todoimpl.runner.scheduler import Scheduler
    from todoimpl.service.cards import CardTask

    from .ports import Retirer, Tasks

log = logging.getLogger("todoimpl.errors")


def quiet(root: Path, card: str, retire: Retirer | None) -> bool:
    """Say whether an umbrella's run lets its children go: none, a resting one, or one that does not drive."""
    try:
        run = store.load(store.run_dir(root, card))
    except StateError:
        return False
    if run is None or run.stage in QUIET or run.stage in CYCLE_ENDS:
        return True
    return retire is not None and run.stage != "shipping" and not retire.driving(card)


def _held(
    tasks: Tasks, root: Path, entries: Sequence[Entry], create: Callable[[str], str], kind: Kind
) -> tuple[str | None, set[str]]:
    """Put the entries on the one note; return its id and the signatures the one notes now hold."""
    notes = file_all(tasks, root, entries, create, kind)
    have = {key for one in notes for key in held(tasks.get_task(one).body)}
    return (notes[-1] if notes else None), have


def _moved(
    tasks: Tasks, root: Path, entries: Sequence[Entry], create: Callable[[str], str], kind: Kind
) -> str | None:
    """Put the entries on the one note; return its id once it holds every one of them, else None."""
    one, have = _held(tasks, root, entries, create, kind)
    if one is None or not {key for e in entries for key in e.keys} <= have:
        return None  # fail closed: a red leaves its card only once the one notes hold it
    return one


def _umbrella(tasks: Tasks, root: Path, card: CardTask, ports: Ports, kind: Kind) -> int:
    """Move an umbrella's open children of the kind onto its one note; close it when no child is left."""
    source = card.item.note_id
    body = tasks.get_task(source).body
    kids = [k for k in note.children(body) if not k.done and kind.takes(k.repo, k.text)]
    if not kids or kind_of(body) is not None or not quiet(root, card.id, ports.retire):
        return 0
    entries = [Entry(k.repo, tuple(signatures(k.text)), _text(root, k)) for k in kids]
    one, have = _held(tasks, root, entries, ports.create, kind)
    kids = [k for k in kids if set(signatures(k.text)) <= have]  # the automatic note takes what fits (T2687)
    if one is None or not kids:
        return 0
    left = tasks.edit_body(source, lambda text_: _drop(text_, [k.label for k in kids]))
    if all(k.done for k in note.children(left)):
        tasks.close_task(source, kind.moved.format(id=one))
        if ports.retire is not None and store.run_dir(root, card.id).exists():
            ports.retire.retire(card.id)
    return len(kids)


def _text(root: Path, kid: note.Child) -> str:
    """Return a child's whole text: an older automatic note's short child keeps it in the run root."""
    from .onenote import full_text  # noqa: PLC0415 - onenote imports this module last

    keys = signatures(kid.text)
    label = Entry(kid.repo, tuple(keys), "").label if keys else kid.label
    return full_text(root, label, kid.text)


def _drop(body: str, labels: list[str]) -> str:
    for label in labels:
        body = note.tick(body, label, "-")
    return body


def _part(  # noqa: PLR0913, PLR0917 - one part, its card, its note's kind and the ports to reach it
    tasks: Tasks, root: Path, card: CardTask, part: Part, ports: Ports, kind: Kind
) -> int:
    """Move a repo card's open part of the kind onto its one note, then close it in place (no renumbering)."""
    items = split_items(tasks.get_task(part.note_id))
    item = items[part.index] if part.index < len(items) else None
    if item is None or item.title != part.title or item.status == "done" or card.repo is None:
        return 0
    if (one := _moved(tasks, root, [entry(card.repo, part.title, item.body)], ports.create, kind)) is None:
        return 0
    tasks.close_item(item, kind.moved.format(id=one))
    return 1


def _resting(root: Path, card: str) -> bool:
    try:
        run = store.load(store.run_dir(root, card))
    except StateError:
        return False
    return run is None or run.stage in CYCLE_ENDS


@dataclass(frozen=True)
class Ports:
    """What `fold` changes besides the notes: the Scheduler (rest a closed umbrella's run), the note CLI."""

    retire: Retirer | None = None
    create: Callable[[str], str] = create_umbrella


def _parts(root: Path, card: CardTask, kind: Kind, retire: Retirer | None) -> tuple[list[Part], bool]:
    """Return a repo card's open parts of the kind that no older section run holds, and whether they are all.

    A resting card gives them up. So does one whose run waits with no drive (queued, paused on the limit) once
    every open part is of the kind: it is retired after (live 2026-11-30: private signal-bot sat queued at
    `plan` holding only its three no-limit reds, so they never joined the private note, T2641).
    """
    open_ = [p for p in card.parts if p.actionable]
    taken = [p for p in open_ if kind.takes(card.repo, p.body) and live_reason(root, [p.key]) is None]
    if _resting(root, card.id) or (kind.single and quiet(root, card.id, retire)):
        # T2687: kuhy's own parts stay a note of their own; the tickets leave any card that drives nothing
        return taken, bool(taken) and len(taken) == len(open_) and not _resting(root, card.id)
    whole = bool(taken) and len(taken) == len(open_) and quiet(root, card.id, retire)
    return (taken, True) if whole else ([], False)


def _from_card(tasks: Tasks, root: Path, card: CardTask, ports: Ports, kind: Kind) -> int:
    """Move a repo card's parts of the kind; retire an idle card they all left."""
    parts, whole = _parts(root, card, kind, ports.retire)
    moved = sum(_part(tasks, root, card, part, ports, kind) for part in parts)
    if whole and moved == len(parts) and ports.retire is not None:
        ports.retire.retire(card.id)
        log.info("repo card %s retired: its tickets went onto %s", card.id, kind.file)
    return moved


def _reds(card: CardTask, kind: Kind) -> bool:
    """Say whether an umbrella card has an open child of the kind (from the board's copy of its text)."""
    return note.is_umbrella(card.body) and any(
        kind.takes(k.repo, k.text) for k in note.children(card.body) if not k.done
    )


def fold(
    root: Path, cards: Sequence[CardTask], tasks: Tasks, ports: Ports | None = None, kind: Kind = AUTO
) -> int:
    """Move every open ticket of the kind outside its one note into it (made when needed); return how many.

    A one-note's misplaced child is not moved here: `offfree.evict` drops it and the loop files it anew. A
    todo error leaves that card to the next tick.
    """
    ports = ports or Ports()
    moved = 0
    for card in cards:
        if card.status in CLOSED or kind_of(card.body) is not None:
            continue
        try:  # one card the todo app cannot answer for never holds the others back
            if card.parts:
                moved += _from_card(tasks, root, card, ports, kind)
            elif _reds(card, kind):
                moved += _umbrella(tasks, root, card, ports, kind)
        except TodoError as exc:
            log.warning("no-limit reds of %s not folded: %s", card.id, exc)
    return moved


class SchedulerRetire:
    """The Scheduler as the fold's `Retirer`: a closed umbrella's run rests at `done_manually` (T2623)."""

    def __init__(self, sched: Scheduler) -> None:  # noqa: D107
        self.sched = sched

    def driving(self, card: str) -> bool:  # noqa: D102
        from todoimpl.runner import stopping  # noqa: PLC0415 - the scheduler imports the service

        return stopping.driving(self.sched, card)

    def retire(self, card: str) -> None:  # noqa: D102
        from todoimpl.runner.scheduler import RunnerError  # noqa: PLC0415 - the scheduler imports the service

        try:
            self.sched.done_manually(card, title=AUTO.title)
        except RunnerError as exc:
            log.warning("folded umbrella %s not rested: %s", card, exc.message)
