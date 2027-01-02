"""A terminal session closes its own finished tickets: `python -m todoimpl.errors.close <card> <name>...`.

Every card is a terminal session since a4dee20 (DOCS-term.md), so the board no longer ticks an umbrella child
or closes a ticket's section when its fix ships: a finished ticket stayed open until kuhy clicked Done, and
its error stayed a `ticket` (`shipmark.py`). The session runs this once a ticket is fixed, pushed and
deployed. A name is one of:

- an umbrella child of the card's note: its box label (`6bb3e5b5-0`, or the bare `6bb3e5b5` for the first
  box of that id) or its run id (`52aa4dbd-3`); its box is ticked (`- [x]`);
- a part `<note id8>-<section index>` (`### Part <key>:` in the prompt), or the card itself for a section
  card; its section is closed (`TodoClient.close_item`). A key from before the repo's notes were folded into
  one (`repotask/automerge.py`) still names its part (`renamed`).

Every name is checked before any write. Only automatic work closes so (an `Error-Signature:` or `Reset-Key:`
line, `marks.own`): kuhy's own parts wait for his Done click. Then the signatures of what closed are marked
shipped. An umbrella note stays open when its last box is ticked: closing it would move the card to Done and
end the session that runs this (`service/notedone.py`); kuhy's Done click closes it. A note whose last section
closes is done, and a card left with no open part moves to Done, which ends its session: close it last.
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.board.state import run_root
from todoimpl.repotask import ledger as ship_ledger
from todoimpl.repotask.ids import repo_card_id
from todoimpl.runner import dartside
from todoimpl.todo_mcp.items import split_items
from todoimpl.todo_mcp.model import TodoError, is_absent
from todoimpl.umbrella import note

from . import marks, shipmark

if TYPE_CHECKING:
    from collections.abc import Callable

    from todoimpl.todo_mcp.items import Item
    from todoimpl.todo_mcp.model import Task

    from .ports import Tasks

EVIDENCE = "closed by its session: fixed, pushed and deployed"
_ID8 = 8


class CloseError(Exception):
    """A name that cannot be closed; nothing was written."""


@dataclass(frozen=True)
class Target:
    """One thing to close: an umbrella child's box (`label`) or a part's section (`item`)."""

    name: str
    note: str
    title: str
    text: str
    done: bool
    label: str | None = None
    item: Item | None = None


def command(card: str, root: Path) -> str:
    """Return the shell line a prompt hands to the session: the Dart program, else this module on the path."""
    program = dartside.program("board", "close_tickets")
    if program is not None:
        return f"{program} --root {root} {card}"
    src = Path(__file__).resolve().parents[2]
    return f"PYTHONPATH={src} {sys.executable} -m todoimpl.errors.close --root {root} {card}"


def hint(card: str, root: Path) -> str:
    """Return the prompt's paragraph on closing finished tickets (a card that holds any, DOCS-term.md)."""
    return (
        "Closing finished tickets: the board no longer closes them for you. Once a ticket here is fixed, "
        "pushed and deployed (or its live check shows it already fine), close it at once with:\n"
        f"{command(card, root)} <name> [<name>...]\n"
        "A name is the label in its box (`- [ ] kuhyx/<repo> (<label>)`) or a part key (`### Part <key>:`). "
        "It ticks the box or closes the part's section and marks the ticket's errors shipped, so their source "
        "is told they are fixed. kuhy's own parts are his to close. Closing the card's last open part moves "
        "the card to Done and ends this session: run that one last."
    )


def has_tickets(texts: list[str]) -> bool:
    """Say whether any of the texts is automatic work this command closes."""
    return any(marks.own(text) for text in texts)


class _Notes:
    """Each note read once per run of the command; a note that is not there reads as None."""

    def __init__(self, tasks: Tasks) -> None:
        self.tasks = tasks
        self._seen: dict[str, Task | None] = {}

    def get(self, id8: str) -> Task | None:
        if id8 not in self._seen:
            try:
                self._seen[id8] = self.tasks.get_task(id8)
            except TodoError as err:
                if not is_absent(err):  # no answer or a bad token says nothing about the note
                    raise
                self._seen[id8] = None
        return self._seen[id8]


def _child(notes: _Notes, card: str, name: str) -> Target | None:
    """Return the umbrella child the name means, None when the card has no umbrella or no such child."""
    note8 = card.partition("-")[0]
    task = notes.get(note8)
    if task is None or not note.is_umbrella(task.body):
        return None
    kids = note.children(task.body, note8)
    kid = next((k for k in kids if name in {k.label, k.cid}), None)
    kid = kid or next((k for k in kids if "-" not in name and k.key == name and k.occ == 0), None)
    if kid is None:
        return None
    if kid.dropped:
        msg = f"{name}: dropped from the umbrella ([-]), not closed here"
        raise CloseError(msg)
    return Target(name, note8, kid.title, kid.text, kid.done, label=kid.label)


def _part(notes: _Notes, card: str, name: str) -> Target:
    """Return the part `<note id8>-<index>` of this card."""
    note8, _, index = name.rpartition("-")
    task = notes.get(note8) if len(note8) == _ID8 and index.isdigit() else None
    if task is None:
        msg = f"{name}: no umbrella child or part of {card} has this name"
        raise CloseError(msg)
    if note.is_umbrella(task.body):
        msg = f"{name}: note {note8} is an umbrella; name one of its children (its box label)"
        raise CloseError(msg)
    items = split_items(task)
    if int(index) >= len(items):
        msg = f"{name}: note {note8} has no section {index}"
        raise CloseError(msg)
    item = items[int(index)]
    if card.partition("-")[0] != note8 and (not item.repo or repo_card_id(item.repo) != card):
        msg = f"{name}: not a part of card {card}"
        raise CloseError(msg)
    return Target(name, note8, item.title, item.body, item.status == "done", item=item)


def renamed(root: Path, card: str) -> dict[str, str]:
    """Return the new key of each part whose note was folded into another since the session was told the old."""
    try:
        st = store.load(root / card)
    except StateError:
        return {}
    return (st.extra.get("moved_parts") or {}) if st else {}  # term/parts.py MOVED, which imports this module


def resolve(tasks: Tasks, card: str, names: list[str], moved: dict[str, str] | None = None) -> list[Target]:
    """Return what each name closes; raise CloseError naming the first that cannot close, before any write."""
    notes = _Notes(tasks)
    found = []
    for name in dict.fromkeys(names):
        target = _child(notes, card, name) or _part(notes, card, (moved or {}).get(name, name))
        if not marks.own(target.text):
            msg = f"{name}: kuhy's own work (no Error-Signature or Reset-Key line); his Done click closes it"
            raise CloseError(msg)
        found.append(target)
    return found


def _tick(labels: list[str]) -> Callable[[str], str]:
    def change(body: str) -> str:
        for label in labels:
            body = note.tick(body, label)
        return body

    return change


def close(  # noqa: PLR0913 - the todo app, the run root, what to close and the evidence, all injectable
    tasks: Tasks,
    root: Path,
    card: str,
    names: list[str],
    evidence: str = EVIDENCE,
    now: float | None = None,
    head: Callable[[str], str] | None = None,
) -> list[str]:
    """Close the named tickets of `card` and mark their errors shipped; return one line per thing done."""
    targets = resolve(tasks, card, names, renamed(root, card))
    now = time.time() if now is None else now
    lines = [f"already closed: {t.name}" for t in targets if t.done]
    boxes: dict[str, list[str]] = {}
    for t in targets:
        if not t.done and t.label is not None:
            boxes.setdefault(t.note, []).append(t.label)
    for note8, labels in boxes.items():
        tasks.edit_body(note8, _tick(labels))
        lines += [f"ticked: {label}" for label in labels]
    for t in targets:
        if not t.done and t.item is not None:
            tasks.close_item(t.item, evidence)
            lines.append(f"closed: {t.name}")
    closed = [(t.name, t.title) for t in targets if not t.done]
    if closed and (root / card).is_dir():
        ship_ledger.record(root, card, closed, "close", now)
    shipped = shipmark.mark(root, [t.text for t in targets], now, head)
    lines += [f"{key}: {what}" for key, what in shipped.items()]
    return lines


def main(argv: list[str] | None = None) -> int:
    """Close the tickets; print what happened, or why nothing was written (exit 1)."""
    from todoimpl.todo_mcp.client import TodoClient  # noqa: PLC0415 - the real todo app only here

    cli = argparse.ArgumentParser(prog="close", description="Close a card's finished tickets.")
    cli.add_argument("--root", type=Path, default=None, help="the board's run root (default: $TODOIMPL_HOME)")
    cli.add_argument("--evidence", default=EVIDENCE, help="the evidence a closed section keeps")
    cli.add_argument("card", help="the card id, e.g. 52aa4dbd-0")
    cli.add_argument("names", nargs="+", help="umbrella child labels or run ids, or part keys")
    args = cli.parse_args(argv)
    try:
        lines = close(TodoClient.from_env(), args.root or run_root(), args.card, args.names, args.evidence)
    except (CloseError, TodoError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
