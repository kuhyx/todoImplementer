"""One todo note per repo (kuhy's rule): merge a repo's open notes into one.

The board does this by itself (`automerge.py`); by hand,
`python -m todoimpl.repotask.migrate` prints the plan and writes nothing; `--apply` does it. Sections move
as `## ` sections to the end of the repo's target note (no existing section id changes), then the emptied
note is closed with evidence `merged into <target id8>`. A note with an older run in flight is skipped until
the run is shipped or cancelled: moving its sections would orphan the run's branch and dir.
DOCS-repotask-migrate.md has the rules.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.board.state import run_root
from todoimpl.todo_mcp.client import TodoClient
from todoimpl.todo_mcp.items import sections
from todoimpl.todo_mcp.model import Task, TodoError
from todoimpl.umbrella.note import is_umbrella

from . import legacy
from .fold import blocks, flat, fold, open_sections
from .ids import norm

if TYPE_CHECKING:
    from collections.abc import Callable

BUSY = "an older run is still in flight"
FULL = "does not fit: a note holds at most 15 KB"
OPEN = ("todo", "in progress")


@dataclass
class RepoPlan:
    """The notes to fold into one kept note; `skipped` says why a note of the repo stays by itself."""

    repo: str
    target: str
    sources: list[str] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)


def _busy(root: Path, note: Task) -> bool:
    count = max(len(sections(note.body)), 1)
    return any(legacy.in_flight(root, f"{note.id[:8]}-{i}") for i in range(count))


def _place(kept: list[Task], note: Task) -> int | str:
    """Return which kept note takes this one, or why none does.

    The todo app can hide the notes Claude made, so a note of kuhy's never goes into one of those.
    """
    why = FULL
    for at, target in enumerate(kept):
        if target.created_by == "claude" != note.created_by:
            continue
        try:
            new = fold(target, note)
        except TodoError as exc:
            why = str(exc)
            continue
        if new.fits:
            kept[at] = replace(target, title=new.title, body=new.body, priority=new.priority, done_check=None)
            return at
    return why


def plan(notes: list[Task], root: Path) -> list[RepoPlan]:
    """Return the folds of every repo with more than one open note (umbrellas and repo-less notes never merge).

    A repo has one plan; a second only when its notes do not fit in one (15 KB).
    """
    by_repo: dict[str, list[Task]] = {}
    for note in notes:
        if note.repo and not is_umbrella(note.body):
            by_repo.setdefault(norm(note.repo), []).append(note)
    plans = []
    for group in by_repo.values():
        if len(group) < 2:  # noqa: PLR2004 - one note is already what the rule asks for
            continue
        busy = {note.id for note in group if _busy(root, note)}
        order = sorted(
            group, key=lambda n: (n.id not in busy, n.created_by == "claude", -len(sections(n.body)), n.id)
        )
        kept: list[Task] = []
        found: list[RepoPlan] = []
        for note in order:
            at = BUSY if note.id in busy and kept else _place(kept, note)
            if isinstance(at, int):
                found[at].sources.append(note.id[:8])
                continue
            if kept:
                found[0].skipped[note.id[:8]] = at
            kept.append(note)
            found.append(RepoPlan(note.repo or "", note.id[:8]))
        plans += [one for one in found if one is found[0] or one.sources]
    return sorted(plans, key=lambda p: p.repo)


def move(
    client: TodoClient,
    one: RepoPlan,
    source_id: str,
    *,
    unchanged: Callable[[Task], bool] = lambda _note: True,
    rekey: Callable[[dict[str, str]], None] = lambda _moved: None,
) -> int:
    """Append the source's open sections to the target, check they arrived, close the source.

    Both notes are read fresh and must still be open and `unchanged`; a source edited while the target was
    written gets its target put back. `rekey` learns the new part keys before the source closes.
    """
    with client.writing():
        source, target = client.get_task(source_id), client.get_task(one.target)
        for note in (source, target):
            if note.status not in OPEN or not unchanged(note):
                msg = f"{note.id[:8]} changed meanwhile: nothing was merged"
                raise TodoError(msg)
        new = fold(target, source)
        if new.added:
            keep = {k: getattr(target, k) for k in ("title", "body", "priority", "status")}
            fields = {k: getattr(new, k) for k, was in keep.items() if getattr(new, k) != was}
            updated = client.update_task(one.target, **fields)
            have = open_sections(updated.body).values()
            if missing := [text for _, text in blocks(source) if flat(text) not in have]:
                msg = f"{one.target} did not take the sections of {source_id} ({len(missing)}): nothing was closed"
                raise TodoError(msg)
            if client.get_task(source_id) != source:
                client.update_task(one.target, **{k: keep[k] for k in fields})
                msg = f"{source_id} changed meanwhile: {one.target} was put back"
                raise TodoError(msg)
        rekey(new.moved)
        client.close_task(source_id, f"merged into {one.target}")
        return new.added


def open_notes(client: TodoClient, tries: int = 3) -> list[Task]:
    """List the open notes in full; a note closed between listing and fetch (others write too) is retried."""
    for attempt in range(1, tries + 1):
        try:
            return client.list_tasks(full=True)
        except TodoError:
            if attempt == tries:
                raise
    return []  # pragma: no cover - the loop returns or raises


def render(plans: list[RepoPlan], *, applied: bool) -> list[str]:
    """Return the report lines, ending with the counts."""
    lines = []
    for one in plans:
        lines.append(f"{one.repo}: into {one.target} <- {', '.join(one.sources) or '(none yet)'}")
        lines += [f"  skipped {note}: {why}" for note, why in one.skipped.items()]
    merging = sum(len(one.sources) for one in plans)
    skipped = sum(len(one.skipped) for one in plans)
    verb = "merged" if applied else "would merge"
    lines.append(
        f"repos with more than one note: {len(plans)}; notes {verb}: {merging}; "
        f"skipped (run in flight or no room): {skipped}"
    )
    return lines


def main(argv: list[str] | None = None, client: TodoClient | None = None) -> int:
    """Print the plan; with `--apply` carry it out. Exit 1 when the todo app refuses something."""
    cli = argparse.ArgumentParser(prog="migrate", description="Merge each repo's open notes into one note.")
    cli.add_argument("--apply", action="store_true", help="write the merge; without it nothing is changed")
    cli.add_argument(
        "--root", type=Path, default=None, help="run root holding the older runs (default: the board's)"
    )
    args = cli.parse_args(argv)
    root = args.root or run_root()
    try:
        todo = client or TodoClient.from_env()
        plans = plan(open_notes(todo), root)
        if args.apply:
            for one in plans:
                for source in one.sources:
                    move(todo, one, source)
    except TodoError as exc:
        print(f"todo app: {exc}", file=sys.stderr)
        return 1
    print("\n".join(render(plans, applied=args.apply)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
