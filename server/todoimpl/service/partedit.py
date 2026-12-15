"""Write a part's new title and text into its note section (856c0f0a), then show it on the card at once.

Also the Done when input: a `Done:` line added to a card Start refuses for lacking one (56478566).

The route has already checked the card offers the edit (board/partedit.py). This is the one narrow path for
a part's own text: `ItemView.update_task` keeps refusing title and body edits through a card.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl import notesize
from todoimpl.http.backend import BackendError
from todoimpl.todo_mcp.edit import EditError
from todoimpl.todo_mcp.items import Item
from todoimpl.todo_mcp.model import TodoError, UnreachableError, upstream_text

if TYPE_CHECKING:
    from todoimpl.repotask.model import Part
    from todoimpl.todo_mcp.client import TodoClient

    from .cache import TaskCache
    from .cards import CardTask

BAD, UPSTREAM, CONFLICT, MISSING = "bad_request", "upstream_unavailable", "conflict", "not_found"


class PartEditService:
    """Edits one open part of a repo card through the todo MCP client."""

    def __init__(self, client: TodoClient, cache: TaskCache) -> None:
        """Keep the client that writes and the cache that shows the result."""
        self._client = client
        self._cache = cache

    def _find(self, card: str, key: str) -> tuple[CardTask, Part]:
        task = next((t for t in self._cache.snapshot().tasks if t.id == card), None)
        part = next((p for p in task.parts if p.key == key), None) if task is not None else None
        if task is None or part is None:
            msg = f"card {card} has no part {key}"
            raise BackendError(MISSING, msg)
        return task, part

    def edit(self, card: str, part: str, title: str, body: str) -> None:
        """Rewrite the part's section (or its section-less note); refusals are BackendError."""
        task, found = self._find(card, part)
        item = Item(found.note_id, found.index, found.title, found.body, task.repo, "todo", found.done_check)
        self._write(task, item, title, body)

    def add_done(self, card: str, text: str) -> None:
        """Add `Done: <text>` to the card's text (a repo card: its first open part), so Start can go (56478566).

        Start refuses a note of kuhy's with no done line; the card offers this input in its place.
        """
        task = next((t for t in self._cache.snapshot().tasks if t.id == card), None)
        if task is None:
            msg = f"unknown task {card}"
            raise BackendError(MISSING, msg)
        found = next((p for p in task.parts if p.actionable), None)
        item = task.item
        if found is not None:
            item = Item(found.note_id, found.index, found.title, found.body, task.repo, "todo", found.done_check)
        body = f"{item.body.rstrip()}\n\nDone: {text.strip()}".strip()
        if not notesize.fits(body):
            raise BackendError(BAD, notesize.TOO_BIG)
        self._write(task, item, item.title, body)
        if task.repo is None:  # a repo-less note has no one-repo read: show the new text until the next fetch
            self._cache.set_body(card, body)

    def _write(self, task: CardTask, item: Item, title: str, body: str) -> None:
        try:
            self._client.edit_section(item, title, body)
        except EditError as exc:
            raise BackendError(BAD, str(exc)) from exc
        except UnreachableError as exc:
            raise BackendError(UPSTREAM, upstream_text(str(exc))) from exc
        except TodoError as exc:  # the section moved or closed since the board read it
            raise BackendError(CONFLICT, str(exc)) from exc
        if task.repo is None:
            self._cache.poke()
            return
        try:
            self._cache.refresh_repo(task.repo)  # the card shows the new text in this reply
        except TodoError:
            self._cache.poke()  # the write landed; the next refresh shows it
