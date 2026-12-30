"""The short title of a tile: which of a card's texts names it (kuhy, 2026-12-30, 1de3f57c-0; DOCS-short-titles.md).

`title` stays the full text: the open card, the search and the todo client need it. `short` names the tile. A repo
card is named after the task it is on, never after its repo; the number of its other tasks follows, "Fix the
login +3 more". The words come from `service/shorttitles.py`.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from .types import shown_title

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from .types import TaskLike

    Short = Callable[[str, str, str | None], str]  # (title, body, repo) -> its short title

MORE = re.compile(r"\s\+(\d+) more$")  # the count `service/donetitle.py` puts after a finished card's first task
OVER = frozenset({"held", "done", "built"})


def named(title: str, more: int) -> str:
    """Return the title with the number of the card's other tasks."""
    return f"{title} +{more} more" if more > 0 else title


def of_card(task: TaskLike, title: str, parts: Sequence[dict[str, Any]] | None, short: Short) -> str:
    """Return a card's short title; `title` and `parts` are the ones its payload shows."""
    if not parts:
        count = MORE.search(title)
        first = title[: count.start()] if count else title
        return named(short(first, "" if count else task.body, task.repo), int(count[1]) if count else 0)
    bodies = {part.key: part.body for part in getattr(task, "parts", ())}
    # every part is looked up, so the title of the next one is there before the run gets to it
    names = {p["id"]: short(shown_title(p["title"]), bodies.get(p["id"], ""), task.repo) for p in parts}
    pool = [p for p in parts if p["state"] not in OVER] or [p for p in parts if p["state"] != "held"] or parts
    now = next((p for p in pool if p["state"] == "working"), pool[0])
    return named(names[now["id"]], len(pool) - 1)
