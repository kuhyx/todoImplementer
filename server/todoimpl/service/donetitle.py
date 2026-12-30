"""What a Done card is called: the work that was done, never only its repo (kuhy, 2026-12-30, ec42c854-0).

An open repo card is named after its repo and says its tasks through its parts. Once the notes are closed no
part is left, so 73 finished cards said a repo name and "done manually". The one automatic note always has the
same title, so 96 more finished cards had one of three. A Done card is named after its first task, and the
number of the others: "Fix the login +3 more". The app then shows the repo as the small label by itself.

The titles come from the click that closed them (`extra[TASKS]`); a shipped card, or one closed before this was
kept, has them in the parts of its last drive (`repotask/files.py`). Only the shown title changes: `item.title`
stays the note's own, which the todo client compares before it writes.
"""

from __future__ import annotations

import os
import re
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from todoimpl.board.status import CYCLE_ENDS, DONE_STAGES, REOPENED
from todoimpl.errors import onenote
from todoimpl.newtask import imagelinks
from todoimpl.repotask import files
from todoimpl.runner.files import read_json
from todoimpl.runner.stopping import TASKS
from todoimpl.umbrella import note

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from todoimpl.board.state import RunState

    from .cards import CardTask

CUT = 70  # a first task longer than this is cut when more follow: a tile shows some 80 letters
_MARK = re.compile(r"\s*\[[0-9a-z-]*\]?$")  # a ticket's own key at the end of its title: `[971debc8]`
_READ: dict[str, tuple[tuple[Any, ...], list[str]]] = {}  # run dir -> its two files' versions, the titles


def line(titles: Iterable[str]) -> str:
    """Return the first title and how many more there are, "" with none."""
    rows = [{"title": text} for one in titles if (text := " ".join(one.split()))]
    if not rows:
        return ""
    first = str(imagelinks.part_titles(rows[:1])[0]["title"])  # an image's markdown is no title
    if len(rows) == 1:
        return first
    if len(first) > CUT:
        first = first[:CUT].rsplit(" ", 1)[0].rstrip(" ,.;:-") + "…"
    return f"{first} +{len(rows) - 1} more"


def of_parts(card: CardTask) -> list[str]:
    """Return the titles a Done manually click on this card closes: a held part runs on its own card."""
    return [part.title for part in card.parts if not part.held]


def of_run(directory: Path, run: RunState, repo: str) -> str:
    """Return the title of a finished repo card; its kept one when that says more than the repo's name."""
    kept = str(run.extra.get("repotask_title") or repo)
    names = {name.lower() for full in (repo, run.repo or repo) for name in (full, full.rpartition("/")[2])}
    if kept.lower() not in names or run.stage not in CYCLE_ENDS or run.extra.get(REOPENED):
        return kept
    closed = run.extra.get(TASKS)
    titles = [str(t) for t in closed] if isinstance(closed, list) else []
    return line(titles or _driven(directory, shipped=run.stage in DONE_STAGES)) or kept


def _version(path: str) -> tuple[int, int] | None:
    try:
        found = os.stat(path)  # noqa: PTH116 - two per finished card on every refresh
    except OSError:
        return None
    return found.st_mtime_ns, found.st_size


def _driven(directory: Path, *, shipped: bool) -> list[str]:
    """Return the titles of the last drive's parts, read once per version; a ship finished the ticked ones."""
    names = (files.PARTS, files.DONE)
    sign = (shipped, *(_version(os.path.join(directory, name)) for name in names))  # noqa: PTH118
    hit = _READ.get(str(directory))
    if hit is None or hit[0] != sign:
        rows = read_json(directory / files.PARTS)
        rows = [r for r in rows if isinstance(r, dict) and r.get("title")] if isinstance(rows, list) else []
        mine = [r for r in rows if not r.get("held")]
        ticked = set(files.read(directory).done) if shipped else set()
        hit = sign, [str(r["title"]) for r in [r for r in mine if r.get("key") in ticked] or mine]
        _READ[str(directory)] = hit
    return hit[1]


def of_note(card: CardTask) -> CardTask:
    """Return an automatic note's card under its own tickets: the done ones, else those not dropped."""
    if not any(onenote.is_one(card.body, kind) for kind in (*onenote.KINDS, *onenote.LEGACY)):
        return card
    kids = note.children(card.body)
    kept = [kid for kid in kids if not kid.dropped]
    shown = [kid for kid in kept if kid.done] or kept or kids
    title = line(_MARK.sub("", kid.title) for kid in shown)
    return replace(card, title=title) if title else card
