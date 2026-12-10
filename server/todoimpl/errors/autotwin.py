"""One issue, one child of the automatic note: a twin signature joins the child of its issue (T2687, T2570).

`twin.py` asks the repo's notes before a part is made. Since T2687 every ticket is a child of the one automatic
note (repo-less), so this asks that note instead: an open child of the record's repo that holds its signature
takes it; one whose whole text (`onenote.full_text`, the note itself keeps only the title and identity lines)
has the same `Error:` line is the same issue under another signature (kartka signs its slow waits per route):
the signature line goes on that child, the record's block on its whole text. Records new in the same tick are
grouped the same way (`group`) before they are filed.

A todo app that cannot answer raises `TodoError`: the caller makes nothing that tick.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.umbrella import note

from . import onenote, twin
from .marks import signatures

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from .ports import Tasks
    from .record import AppError

SIGNATURE = "Error-Signature: "


def issue(app: str, body: str) -> str:
    """Return what makes two tickets one issue: `<app>|<Error: line>`."""
    return f"{app}|{twin.block(body)[1].strip()}"


def _label(kid: note.Child) -> str:
    keys = signatures(kid.text)
    return onenote.Entry(kid.repo, tuple(keys), "").label if keys else kid.key


def join(tasks: Tasks, root: Path, record: AppError, body: str) -> str | None:
    """Put the record on the automatic note's child that holds it or its issue; return its title, else None."""
    found = onenote.find(tasks, root)
    if found is None:
        return None
    wanted = issue(record.app, body)
    for kid in note.children(found.body):
        if kid.done or kid.repo != record.repo:
            continue
        if record.key in signatures(kid.text):
            return kid.title
        whole = onenote.full_text(root, _label(kid), kid.text)
        if wanted not in twin.issues(whole):
            continue
        tasks.edit_body(
            found.id, lambda text, at=kid.index: note.append_to_child(text, at, [SIGNATURE + record.key])
        )
        onenote.save_text(root, _label(kid), "\n".join([whole.rstrip(), *twin.block(body)]))
        return kid.title
    return None


def group(entries: Sequence[tuple[str, onenote.Entry]]) -> list[list[int]]:
    """Return the entries (app, entry) grouped by issue, as index lists in order: one child per group."""
    groups: dict[tuple[str, str], list[int]] = {}
    for n, (app, entry) in enumerate(entries):
        groups.setdefault((entry.repo, issue(app, entry.text)), []).append(n)
    return list(groups.values())


def merged(members: Sequence[onenote.Entry]) -> onenote.Entry:
    """Return one entry for twins: the first's text with each other's block, every signature."""
    first, rest = members[0], members[1:]
    text = "\n".join([first.text.rstrip(), *(line for e in rest for line in twin.block(e.text))])
    return onenote.Entry(first.repo, tuple(key for e in members for key in e.keys), text)
