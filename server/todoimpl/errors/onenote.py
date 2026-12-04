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

The same code keeps a second one-note (kuhy, 2026-11-30, T2641): every error ticket of a private repo that is
not archived, `Tier: haiku` (no manager, each child on Haiku). A `Kind` names the note; `route.of_text` says
which tickets each one takes (`FREE` the default everywhere, so the free note's callers read as before).
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from todoimpl import notesize
from todoimpl.board.status import CLOSED
from todoimpl.runner.files import read_json, write_json
from todoimpl.todo_mcp.compact import trim_ticket
from todoimpl.todo_mcp.model import TodoError
from todoimpl.umbrella import note

from . import route
from .marks import signatures

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from todoimpl.todo_mcp.model import Task

    from .ports import Tasks

log = logging.getLogger("todoimpl.errors")
TITLE = "Fix nolimit.red: the no-limit runner's red steps"
MARKER = "Nolimit: all"
FILE = "nolimit-note.json"  # in the run root: {"id": <note id8>} of the one note
READ_BACK = (1.0, 2.0, 4.0, None)  # seconds between reads of a new note (live, 2026-11-29: not there at once)
MOVED = "moved into {id}: every no-limit red is one card on the free models (T2623)"
FULL = "Full: yes"  # a header line: the note is at the 15 KB cap, new tickets go on a fresh one (T2647)


@dataclass(frozen=True)
class Kind:
    """One one-note: its title, header marker line, tier, id file in the run root, close text and route."""

    title: str
    marker: str
    tier: str
    file: str
    moved: str
    route: str

    def takes(self, repo: str | None, text: str) -> bool:
        """Say whether a ticket (part or child text) of `repo` belongs on this note."""
        return route.of_text(repo, text) == self.route


FREE = Kind(TITLE, MARKER, note.FREE_TIER, FILE, MOVED, route.FREE)
PRIVATE = Kind(
    "Fix private repos' errors: Haiku works them",
    "Private: all",
    note.HAIKU_TIER,
    "private-note.json",
    "moved into {id}: every private repo's error is one card on Haiku (T2641)",
    route.PRIVATE,
)
KINDS = (FREE, PRIVATE)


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
    return Entry(repo, tuple(signatures(body)), trim_ticket(f"{title}\n\n{body.strip()}"))  # T2647


def is_one(body: str, kind: Kind = FREE) -> bool:
    """Say whether a note is that one-note: its header has the kind's marker line (`Nolimit: all`)."""
    return note.is_umbrella(body) and kind.marker in _head(body)


def _head(body: str) -> list[str]:
    return [line.strip() for line in body.split("\n## ", 1)[0].split("\n")]


def is_full(body: str) -> bool:
    """Say whether a one-note is marked full: it drains its open children and takes no new one (T2647)."""
    return FULL in _head(body)


def mark_full(body: str) -> str:
    """Return the body with the `Full: yes` header line (after the marker line), once."""
    if is_full(body):
        return body
    lines = body.split("\n")
    at = next((n for n, line in enumerate(lines) if line.startswith("## ")), len(lines))
    marker = next((n for n in range(at) if lines[n].strip() in {k.marker for k in KINDS}), at - 1)
    return "\n".join([*lines[: marker + 1], FULL, *lines[marker + 1 :]])


def kind_of(body: str) -> Kind | None:
    """Return the one-note kind of a note, None for any other note."""
    return next((kind for kind in KINDS if is_one(body, kind)), None)


def held(body: str) -> set[str]:
    """Return the signatures of the note's open children."""
    return {key for kid in note.children(body) if not kid.done for key in signatures(kid.text)}


def text(entries: Sequence[Entry], kind: Kind = FREE) -> str:
    """Return a new note holding these children."""
    head = f"# {kind.title}\nUmbrella: per-repo\nTier: {kind.tier}\n{kind.marker}"
    return note.add_children(head, [(e.repo, e.label, e.text) for e in entries])


def grow(body: str, entries: Sequence[Entry]) -> str:
    """Return the body with the entries whose signatures no open child holds yet appended."""
    have = held(body)
    new = [e for e in entries if not set(e.keys) <= have]
    return note.add_children(body, [(e.repo, e.label, e.text) for e in new])


def _open(task: Task, kind: Kind) -> bool:
    return task.status not in CLOSED and is_one(task.body, kind) and not is_full(task.body)


def find(tasks: Tasks, root: Path, kind: Kind = FREE) -> Task | None:
    """Return the one note, read fresh: the id kept in the run root, else an open repo-less note so titled."""
    saved = read_json(root / kind.file)
    if isinstance(saved, dict) and isinstance(saved.get("id"), str):
        try:
            task = tasks.get_task(saved["id"])
        except TodoError:  # deleted in the todo app, or it is down: the list below says which
            task = None
        if task is not None and _open(task, kind):
            return task
    for listed in tasks.list_tasks(no_repo=True):  # the list shows a CLI note's first line raw: `# <title>`
        if listed.title.removeprefix("# ").strip() != kind.title:
            continue
        if (task := tasks.get_task(listed.id)) is not None and _open(task, kind):
            write_json(root / kind.file, {"id": task.id})
            return task
    return None


def file(
    tasks: Tasks,
    root: Path,
    entries: Sequence[Entry],
    create: Callable[[str], str] = create_umbrella,
    kind: Kind = FREE,
) -> str | None:
    """Put the entries on the one note (made when there is none); return its id, None when nothing was asked.

    TodoError when the todo app cannot answer or the new note does not read back as the one note.
    """
    notes = file_all(tasks, root, entries, create, kind)
    return notes[-1] if notes else None


def _fitting(title: str, body: str, entries: Sequence[Entry]) -> int:
    """Return how many of the entries (in order) the body takes within 15 KB, at least one on a new note."""
    n = 0
    while n < len(entries) and notesize.fits(title, grow(body, entries[: n + 1])):
        n += 1
    return n


def file_all(
    tasks: Tasks,
    root: Path,
    entries: Sequence[Entry],
    create: Callable[[str], str] = create_umbrella,
    kind: Kind = FREE,
) -> list[str]:
    """Put the entries on the one note, and on new ones past 15 KB; return the ids of the notes written to.

    A note the next entry would push past 15 KB is marked full (`Full: yes`): it drains what it holds and a
    new note takes the rest (T2647). A child never moves, its run id is its place.
    """
    if not entries:
        return []
    found, notes = find(tasks, root, kind), []
    rest = list(entries)
    if found is not None:
        have = held(found.body)
        rest = [e for e in rest if not set(e.keys) <= have]
        take = _fitting(found.title, found.body, rest)
        if take:
            tasks.edit_body(found.id, lambda body: grow(body, rest[:take]))
        notes.append(found.id)
        rest = rest[take:]
        if rest:
            tasks.edit_body(found.id, mark_full)
    while rest:
        take = max(1, _fitting(kind.title, text([], kind), rest))
        made = _create(tasks, root, create, kind, rest[:take])
        notes.append(made)
        rest = rest[take:]
        if rest:
            tasks.edit_body(made, mark_full)
    return notes


def _create(
    tasks: Tasks, root: Path, create: Callable[[str], str], kind: Kind, entries: Sequence[Entry]
) -> str:
    made = create(text(entries, kind))[:8]
    write_json(root / kind.file, {"id": made})  # first: a later tick must find it, never make a second note
    if not is_one(_read_back(tasks, made), kind):  # fail closed: nothing is moved onto a note not there
        msg = f"the new one-note {made} ({kind.marker}) does not read back"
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


from .onefold import Ports, SchedulerRetire, fold, quiet  # noqa: E402 - the fold needs this module first

__all__ = ["Ports", "SchedulerRetire", "fold", "quiet"]
