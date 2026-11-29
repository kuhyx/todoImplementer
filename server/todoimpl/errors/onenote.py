"""Every no-limit red in ONE umbrella note, worked on the free models (kuhy, 2026-11-29, T2623).

The no-limit runner files a red step per repo, step and test (`nolimit-...`, kind `nolimit.red`,
DOCS-nolimit.md). As parts of each repo's card they became dozens of "Fix nolimit.red ..." cards, and Haiku
merged them into as many umbrellas. Now the errors loop files each one as a child of a single repo-less note:

    # Fix nolimit.red: the no-limit runner's red steps
    Umbrella: per-repo
    Tier: free
    Nolimit: all
    - [ ] kuhyx/<repo> (<sha1 of the signature, 8 hex>)
    ## kuhyx/<repo> (<sha1 of the signature, 8 hex>)
    <the ticket: its title, a blank line, its text>

`Tier: free` runs no Claude manager: each child goes through its own pipeline, a public repo's turns on the
free models (`umbrella/rounds.py`). Each tick `fold` also moves every open no-limit child of another
umbrella and every open no-limit part of a repo card into it (box `[-]` or part closed there, the note closed
once nothing is left), so the board keeps exactly one such card. A source whose run drives waits a tick.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.board.status import CLOSED, CYCLE_ENDS
from todoimpl.merge.live import QUIET, live_reason
from todoimpl.runner import freeok
from todoimpl.runner.files import read_json, write_json
from todoimpl.todo_mcp.items import split_items
from todoimpl.todo_mcp.model import TodoError
from todoimpl.umbrella import note

from .marks import nolimit_only, signatures

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from todoimpl.repotask.model import Part
    from todoimpl.runner.scheduler import Scheduler
    from todoimpl.service.cards import CardTask
    from todoimpl.todo_mcp.model import Task

    from .ports import Retirer, Tasks

log = logging.getLogger("todoimpl.errors")
TITLE = "Fix nolimit.red: the no-limit runner's red steps"
MARKER = "Nolimit: all"
FILE = "nolimit-note.json"  # in the run root: {"id": <note id8>} of the one note
READ_BACK = (1.0, 2.0, 4.0, None)  # seconds between reads of a new note (live, 2026-11-29: not there at once)
MOVED = "moved into {id}: every no-limit red is one card on the free models (T2623)"


@dataclass(frozen=True)
class Entry:
    """One child to add: its repo (`kuhyx/<name>`), its signatures and its text (title, blank line, body)."""

    repo: str
    keys: tuple[str, ...]
    text: str

    @property
    def label(self) -> str:
        """Return the checkbox label: 8 hex of the first signature's sha1, the same for the same red."""
        return hashlib.sha1(self.keys[0].encode(), usedforsecurity=False).hexdigest()[:8]


def create_umbrella(text_: str) -> str:
    """Add the note with the todo app's own CLI (the MCP's add_task needs a repo); TodoError when it fails."""
    from todoimpl.merge.apply import MergeError  # noqa: PLC0415 - merge imports the service, which imports this
    from todoimpl.merge.umbrella import create_umbrella as add  # noqa: PLC0415

    try:
        return add(text_)
    except MergeError as exc:
        raise TodoError(exc.message) from exc


def entry(repo: str, title: str, body: str) -> Entry:
    """Return the child of a ticket (or a part) of `repo`."""
    return Entry(repo, tuple(signatures(body)), f"{title}\n\n{body.strip()}")


def is_one(body: str) -> bool:
    """Say whether a note is the one no-limit umbrella: its header has the `Nolimit: all` line."""
    head = body.split("\n## ", 1)[0]
    return note.is_umbrella(body) and any(line.strip() == MARKER for line in head.split("\n"))


def held(body: str) -> set[str]:
    """Return the signatures of the note's open children."""
    return {key for kid in note.children(body) if not kid.done for key in signatures(kid.text)}


def text(entries: Sequence[Entry]) -> str:
    """Return a new note holding these children."""
    head = f"# {TITLE}\nUmbrella: per-repo\nTier: {note.FREE_TIER}\n{MARKER}"
    return note.add_children(head, [(e.repo, e.label, e.text) for e in entries])


def grow(body: str, entries: Sequence[Entry]) -> str:
    """Return the body with the entries whose signatures no open child holds yet appended."""
    have = held(body)
    new = [e for e in entries if not set(e.keys) <= have]
    return note.add_children(body, [(e.repo, e.label, e.text) for e in new])


def _open(task: Task) -> bool:
    return task.status not in CLOSED and is_one(task.body)


def find(tasks: Tasks, root: Path) -> Task | None:
    """Return the one note, read fresh: the id kept in the run root, else an open repo-less note so titled."""
    saved = read_json(root / FILE)
    if isinstance(saved, dict) and isinstance(saved.get("id"), str):
        try:
            task = tasks.get_task(saved["id"])
        except TodoError:  # deleted in the todo app, or it is down: the list below says which
            task = None
        if task is not None and _open(task):
            return task
    for listed in tasks.list_tasks(no_repo=True):  # the list shows a CLI note's first line raw: `# <title>`
        if listed.title.removeprefix("# ").strip() != TITLE:
            continue
        if (task := tasks.get_task(listed.id)) is not None and _open(task):
            write_json(root / FILE, {"id": task.id})
            return task
    return None


def file(
    tasks: Tasks, root: Path, entries: Sequence[Entry], create: Callable[[str], str] = create_umbrella
) -> str | None:
    """Put the entries on the one note (made when there is none); return its id, None when nothing was asked.

    TodoError when the todo app cannot answer or the new note does not read back as the one note.
    """
    if not entries:
        return None
    found = find(tasks, root)
    if found is not None:
        tasks.edit_body(found.id, lambda body: grow(body, entries))
        return found.id
    made = create(text(entries))[:8]
    write_json(root / FILE, {"id": made})  # first: a later tick must find it, never make a second note
    if not is_one(_read_back(tasks, made)):  # fail closed: nothing is moved onto a note that is not there
        msg = f"the new no-limit note {made} does not read back"
        raise TodoError(msg)
    return made


def _read_back(tasks: Tasks, made: str) -> str:
    """Return the new note's body; the MCP may not serve a note the CLI just wrote for a moment."""
    for wait in READ_BACK:
        try:
            return tasks.get_task(made).body
        except TodoError:
            if wait is None:
                raise
            time.sleep(wait)
    return ""


def _quiet(root: Path, card: str, retire: Retirer | None) -> bool:
    """Say whether an umbrella's run lets its children go: none, a resting one, or one that does not drive."""
    try:
        run = store.load(store.run_dir(root, card))
    except StateError:
        return False
    if run is None or run.stage in QUIET or run.stage in CYCLE_ENDS:
        return True
    return retire is not None and run.stage != "shipping" and not retire.driving(card)


def _moved(tasks: Tasks, root: Path, entries: Sequence[Entry], create: Callable[[str], str]) -> str | None:
    """Put the entries on the one note; return its id once it holds every one of them, else None."""
    one = file(tasks, root, entries, create)
    if one is None or not {key for e in entries for key in e.keys} <= held(tasks.get_task(one).body):
        return None  # fail closed: a red leaves its card only once the one note holds it
    return one


def _umbrella(tasks: Tasks, root: Path, card: CardTask, ports: Ports) -> int:
    """Move an umbrella's open no-limit children onto the one note; close it when no child is left."""
    source = card.item.note_id
    body = tasks.get_task(source).body
    kids = [k for k in note.children(body) if not k.done and nolimit_only(k.text) and freeok.public(k.repo)]
    if not kids or is_one(body) or not _quiet(root, card.id, ports.retire):
        return 0
    entries = [Entry(k.repo, tuple(signatures(k.text)), k.text) for k in kids]
    if (one := _moved(tasks, root, entries, ports.create)) is None:
        return 0
    left = tasks.edit_body(source, lambda text_: _drop(text_, [k.label for k in kids]))
    if all(k.done for k in note.children(left)):
        tasks.close_task(source, MOVED.format(id=one))
        if ports.retire is not None and store.run_dir(root, card.id).exists():
            ports.retire.retire(card.id)
    return len(kids)


def _drop(body: str, labels: list[str]) -> str:
    for label in labels:
        body = note.tick(body, label, "-")
    return body


def _part(tasks: Tasks, root: Path, card: CardTask, part: Part, ports: Ports) -> int:
    """Move a repo card's open no-limit part onto the one note, then close it in place (no renumbering)."""
    items = split_items(tasks.get_task(part.note_id))
    item = items[part.index] if part.index < len(items) else None
    if item is None or item.title != part.title or item.status == "done" or card.repo is None:
        return 0
    if (one := _moved(tasks, root, [entry(card.repo, part.title, item.body)], ports.create)) is None:
        return 0
    tasks.close_item(item, MOVED.format(id=one))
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


def _parts(root: Path, card: CardTask) -> list[Part]:
    """Return a resting repo card's open no-limit parts that no older section run holds."""
    if not _resting(root, card.id) or not freeok.public(card.repo):  # a private red stays (T2633)
        return []
    return [
        p for p in card.parts if p.actionable and nolimit_only(p.body) and live_reason(root, [p.key]) is None
    ]


def _reds(card: CardTask) -> bool:
    """Say whether an umbrella card has an open no-limit child (from the board's copy of its text)."""
    return note.is_umbrella(card.body) and any(
        nolimit_only(k.text) for k in note.children(card.body) if not k.done
    )


def fold(root: Path, cards: Sequence[CardTask], tasks: Tasks, ports: Ports | None = None) -> int:
    """Move every open no-limit red outside the one note into it (made when needed); return how many moved.

    A todo error leaves that card to the next tick.
    """
    ports = ports or Ports()
    moved = 0
    for card in cards:
        if card.status in CLOSED or is_one(card.body):
            continue
        try:  # one card the todo app cannot answer for never holds the others back
            if card.parts:
                moved += sum(_part(tasks, root, card, part, ports) for part in _parts(root, card))
            elif _reds(card):
                moved += _umbrella(tasks, root, card, ports)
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
            self.sched.done_manually(card, title=TITLE)
        except RunnerError as exc:
            log.warning("folded umbrella %s not rested: %s", card, exc.message)
