"""Create kuhy's task: images in a fresh dufs folder, a `## title` section linking them, its card at once."""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import replace
from typing import TYPE_CHECKING

from todoimpl import manyrepo
from todoimpl.board.offered import gone
from todoimpl.board.repos import canonical
from todoimpl.http.backend import BackendError
from todoimpl.merge.apply import MergeError
from todoimpl.merge.umbrella import create_umbrella
from todoimpl.service.cards import card_tasks
from todoimpl.todo_mcp.model import TodoError, UnreachableError, upstream_text

from . import images, noteimages, uploads

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path

    from todoimpl.http.newtask import NewTask
    from todoimpl.service.cache import TaskCache
    from todoimpl.service.cards import CardTask
    from todoimpl.todo_mcp.client import TodoClient

log = logging.getLogger("todoimpl.newtask")
UPSTREAM, NOT_FOUND, BAD = "upstream_unavailable", "not_found", "bad_request"

# The lookup forces a fetch that starts after the add (T2046); a few more tries cover a todo app that lists
# the new section a moment late.
_LOOKUPS = 4
_PAUSE_S = 0.5


def _fresh_folder() -> str:
    return str(uuid.uuid4())  # the todo renderer only needs [A-Za-z0-9_-]+, never the note id


def _pictures(task: NewTask) -> tuple[noteimages.Picture, ...]:
    """Check the task's `[Image #N]` refs before anything is written (T2321)."""
    try:
        return noteimages.resolve(task.images, uploads.root())
    except noteimages.ImageError as exc:
        raise BackendError(BAD, str(exc)) from exc


def _real(task: NewTask) -> NewTask:
    """Return the task under its repo's real name, so a folder-guessed owner never files a twin (T2272)."""
    real = canonical(task.repo)
    return task if real == task.repo else replace(task, repo=real)


def _holds(card: CardTask, note8: str, title: str) -> bool:
    """Tell whether this open card carries the section `title` of note `note8` (as a part or the section)."""
    if card.status == "done":
        return False
    found = [(part.note_id[:8], part.title) for part in card.parts] or [(card.item.note_id[:8], card.title)]
    return (note8, title) in found


TWIN_MIN = 40  # characters of title and shared body that make a repeat a twin, not a short common title


def _flat(text: str) -> str:
    return " ".join(text.split()).casefold()


def twin(cards: Iterable[CardTask], title: str, body: str) -> str | None:
    """Return the note id8 of an open note this new one repeats: the same title, one body the start of the other.

    kuhy's note made in the todo app at 13:41 came in again as a board New task at 13:49 (2026-12-15,
    c3b64c37 and f8c35a27): two cards, one ran on Sonnet while the Opus pick sat on the other. The longer
    body is kept (he kept typing in the first one).
    """
    want, text = _flat(title), _flat(body)
    for card in cards:
        if card.status == "done":
            continue
        sections = [(p.note_id, p.title, p.body) for p in card.parts] or [(card.item.note_id, card.title, card.body)]
        for note, other_title, other_body in sections:
            other = _flat(other_body)
            short = min(text, other, key=len)
            related = other.startswith(text) or text.startswith(other)
            if manyrepo.repos_of(other_body) != manyrepo.repos_of(body):  # same words, other repos: no repeat
                continue
            if _flat(other_title) == want and related and len(want) + len(short) >= TWIN_MIN:
                return note[:8]
    return None


def _link(number: int, path: Path, folder: str) -> str:
    """Return the note lines of numbered attachment N: an image renders inline, a file is a link."""
    url = f"{images.URL}/{folder}/{path.name}"
    if noteimages.is_image(path):
        return f"[Image #{number}]\n![]({url})"
    return f"[File #{number}]\n[{path.name}]({url})"


class NewTaskService:
    """Implements todoimpl.http.newtask.NewTaskApi over the todo client and the board cache."""

    def __init__(
        self,
        client: TodoClient,
        cache: TaskCache,
        folder: Callable[[], str] = _fresh_folder,
        known: Callable[[], list[str]] = list,
    ) -> None:
        """Wire the pieces; `folder` names a new image folder (tests pin it), `known` lists GitHub's live repos."""
        self._client = client
        self._cache = cache
        self._folder = folder
        self._known = known

    def create(self, task: NewTask) -> tuple[str, str | None]:
        """Add the section and return (note id8, the card that holds it now; None for a repo-less note)."""
        if task.repos:
            task = self._live(task)
        if task.repos:
            note8 = self._loose(task)
        elif not task.repo:
            return self._loose(task), None
        else:
            note8 = self.add(task)
        card = self.card_of(note8, task)
        if card is None:
            msg = f"note {note8} got the task, but its card is not on the board yet"
            raise BackendError(NOT_FOUND, msg)
        return note8, card

    def _live(self, task: NewTask) -> NewTask:
        """Return the task without its deleted repos (90e6bbdc-0); one left is a plain task of that repo."""
        known = self._known()
        worked = [card.repo for card in self._cache.snapshot().tasks if card.status == "done"]
        names = list(dict.fromkeys(canonical(repo) for repo in task.repos))
        why = {repo: reason for repo in names if (reason := gone(repo, known, worked)) is not None}
        live = [repo for repo in names if repo not in why]
        if why:
            log.warning("new task %r leaves out %s", task.title[:80], "; ".join(why.values()))
        if not live:
            raise BackendError(BAD, next(iter(why.values())))
        if len(live) == 1:
            return replace(task, repo=live[0], repos=())
        return replace(task, repos=tuple(live))

    def _loose(self, task: NewTask) -> str:
        """Add a repo-less note through the todo CLI (MCP add_task needs a repo); triage files it (T2347).

        A task for several repos is such a note too, and its header names them (`manyrepo.py`).
        """
        if task.repos:
            task = replace(task, body=manyrepo.with_repos(task.body, task.repos))
        if not task.images and not task.files and (same := twin(self._cache.snapshot().tasks, task.title, task.body)):
            log.info("new task %r repeats open note %s: not added again", task.title[:80], same)
            return same
        body = self._linked(task)
        try:
            return create_umbrella("\n\n".join([f"# {task.title}", body]).strip(), by="kuhy")[:8]
        except MergeError as exc:
            raise BackendError(UPSTREAM, exc.message) from exc

    def _linked(self, task: NewTask) -> str:
        """Write the task's images and staged files to a fresh folder; return the body with their links."""
        pictures = _pictures(task)
        staged = uploads.claim(task.files, uploads.root())
        if isinstance(staged, str):
            raise BackendError(BAD, staged)
        folder = self._folder() if task.images or staged else ""
        # The uploads stay staged: the next picked repo claims the same ids (T2399).
        paths = noteimages.write(pictures, images.root() / folder, "")
        links = [_link(n, path, folder) for n, path in enumerate(paths, 1)]
        links += images.attach(staged, images.root(), folder)
        return "\n\n".join([task.body, *links]).strip()

    def add(self, task: NewTask) -> str:
        """Add the section and return its note id8; two parts may share a title (T2482).

        A deleted repo is refused before anything is written: its card could never start.
        """
        task = _real(task)
        worked = [card.repo for card in self._cache.snapshot().tasks if card.status == "done"]
        if (why := gone(task.repo, self._known(), worked)) is not None:
            raise BackendError(BAD, why)
        try:
            note = self._client.add_task(task.repo, task.title, self._linked(task), priority=task.priority)
        except TodoError as exc:
            raise BackendError(UPSTREAM, upstream_text(str(exc))) from exc
        return note.id[:8]

    def card_of(self, note8: str, task: NewTask) -> str | None:
        """Return the card holding the section: the snapshot, else fresh reads of its repo; None if never.

        Never the in-flight board fetch, which may predate the add (T2046): a read of the repo alone, or
        of the one note of a task over several repos.
        """
        task = _real(task) if task.repo else task
        for attempt in range(_LOOKUPS + 1):
            if attempt > 1:
                time.sleep(_PAUSE_S)
            if attempt:
                try:
                    if task.repo:
                        self._cache.refresh_repo(task.repo)
                    else:
                        self._cache.lay(note8, card_tasks(self._client.get_task(note8)))
                except UnreachableError as exc:
                    raise BackendError(UPSTREAM, upstream_text(str(exc))) from exc
                except TodoError as exc:
                    if task.repos:  # the CLI's note is not listed yet: look again
                        continue
                    raise BackendError(UPSTREAM, upstream_text(str(exc))) from exc
            snap = self._cache.snapshot().tasks
            if task.repos:  # by the note alone: a repeat's title may differ in case
                card = next((c.id for c in snap if c.item.note_id[:8] == note8 and c.status != "done"), None)
            else:
                card = next((c.id for c in snap if _holds(c, note8, task.title)), None)
            if card is not None:
                return card
        return None

    def adopt(self, task: NewTask, key: str) -> tuple[str, str] | None:
        """Return (note id8, card) of the open section this very task became before (`key` in its body).

        A handoff rerun after a half-finished one finds its own task here (T2047), by the key alone: titles
        may repeat (T2482). None when there is none (or its card never shows). One repo listing, so a batch
        does not pay one per check.
        """
        task = _real(task)
        try:
            notes = self._client.list_tasks(repo=task.repo, full=True)
        except TodoError as exc:
            raise BackendError(UPSTREAM, upstream_text(str(exc))) from exc
        own = next(
            ((n, c) for n in notes for c in card_tasks(n) if c.status != "done" and key in c.body), None
        )
        if own is None:
            return None
        note8 = own[0].id[:8]
        card = self.card_of(note8, replace(task, title=own[1].title))
        return None if card is None else (note8, card)
