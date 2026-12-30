"""Cards of fully closed notes: the todo app stops listing a note once every section is shipped and closed.

A run that rests at `done_manually` (T2064) keeps its card the same way.

The run dir is the memory: an item whose state.json says `shipped` keeps its card on the board (Done column)
after its note left `list_tasks`. A closed note never changes, so it is fetched once and its cards are kept.
"""

from __future__ import annotations

import contextlib
import json
import logging
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from todoimpl import atomic
from todoimpl.board.parse import StateError
from todoimpl.board.repos import canonical
from todoimpl.board.state import FILE, peek
from todoimpl.board.status import CYCLE_ENDS, DONE_STAGES, MANUAL_STAGE, REOPENED
from todoimpl.repotask.ids import norm, repo_card_id
from todoimpl.todo_mcp.items import Item
from todoimpl.todo_mcp.model import Task

from . import donetitle, repoalias
from .cards import CardTask, card_tasks

if TYPE_CHECKING:
    from collections.abc import Collection
    from pathlib import Path

    from todoimpl.todo_mcp.client import TodoClient


log = logging.getLogger("todoimpl.service")


class ClosedNotes:
    """Finds shipped run dirs whose note is no longer open and memoizes the cards of those notes."""

    def __init__(self, client: TodoClient, root: Path) -> None:
        """`root` is the run root holding one `<id8>-<n>` dir per item.

        The fetched notes are also kept in `<root>/kept`: a restart does not fetch hundreds of them again.
        """
        self._client = client
        self._root = root
        self._cards: dict[str, list[CardTask]] = {}
        self._store = root / "kept" / "closed-notes.json"
        self._notes = self._stored()

    def _stored(self) -> dict[str, dict[str, Any]]:
        with contextlib.suppress(OSError, ValueError):
            found = json.loads(self._store.read_bytes())
            if isinstance(found, dict):
                return found
        return {}

    def _save(self) -> None:
        with contextlib.suppress(OSError):
            atomic.write_text(self._store, json.dumps(self._notes, ensure_ascii=False), durable=False)

    def _note(self, id8: str) -> Task:
        """Return the closed note: the kept copy, else a fetch."""
        with contextlib.suppress(KeyError, TypeError):  # none kept, or other fields than a Task has now
            return Task(**self._notes[id8])
        note = self._client.get_task(id8)
        self._notes[id8] = asdict(note)
        return note

    def cards(self, open_ids: set[str], on_board: Collection[str] = ()) -> list[CardTask]:
        """Return the cards of closed notes with a shipped item; a failed fetch skips that note this round.

        `on_board` = the card ids already shown: a shipped repo task is a Done card only when none is open.
        """
        board = set(on_board)
        found = [
            c for c in self._repo_cards() if c.id not in board and repo_card_id(c.repo or "") not in board
        ]
        before = set(self._notes)
        for id8 in open_ids & self._notes.keys():  # reopened: its text may change before it closes again
            del self._notes[id8]
            self._cards.pop(id8, None)
        for id8 in sorted(self._shipped_ids() - open_ids):
            if id8 not in self._cards:
                try:
                    self._cards[id8] = [donetitle.of_note(c) for c in card_tasks(self._note(id8))]
                except Exception as exc:  # noqa: BLE001 - one unreachable closed note must not blank the board
                    log.warning("closed note %s not fetched: %s", id8, exc)
                    continue
            found.extend(repoalias.card(card) for card in self._cards[id8])
        if set(self._notes) != before:
            self._save()
        return found

    def _shipped_ids(self) -> set[str]:
        """Return the note id8 of every run dir whose state is `shipped`, or that a message opened again."""
        ids: set[str] = set()
        if not self._root.is_dir():
            return ids
        for directory in self._root.iterdir():
            id8, _, index = directory.name.rpartition("-")
            if not (id8 and index.isdigit() and (directory / FILE).is_file()):
                continue
            try:
                run = peek(directory)
            except StateError:
                continue
            if (
                run is not None
                and (run.stage in (*DONE_STAGES, MANUAL_STAGE) or run.extra.get(REOPENED))
                and not run.extra.get("repotask")
            ):
                ids.add(id8)
        return ids

    def _repo_cards(self) -> list[CardTask]:
        """Done cards of repo tasks whose last cycle shipped; the run dir holds all there is to know.

        Run dirs of one real repo under two names (T2272) give one card: the real name's own dir, else the
        newest run.
        """
        found: dict[str, tuple[tuple[bool, float], CardTask]] = {}
        for directory in sorted(self._root.iterdir()) if self._root.is_dir() else []:
            if not (directory / FILE).is_file():
                continue
            try:
                run = peek(directory)
            except StateError:
                continue
            if run is None or not run.extra.get("repotask") or not run.repo:
                continue
            if run.stage not in CYCLE_ENDS and not run.extra.get(REOPENED):
                continue
            repo = canonical(run.repo)
            title = str(run.extra.get("repotask_title") or repo)
            shown = donetitle.of_run(directory, run, repo)
            item = Item(directory.name.partition("-")[0], 0, title, run.note_body or "", repo, "done", None)
            rank, key = (directory.name == repo_card_id(repo), run.updated), norm(repo)
            if key not in found or rank > found[key][0]:
                found[key] = (
                    rank,
                    CardTask(directory.name, shown, item.body, repo, "done", "medium", None, item),
                )
        return [card for _, card in found.values()]
