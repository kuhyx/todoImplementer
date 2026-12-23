"""The open notes of one repo become one note, by themselves (DOCS-repotask-migrate.md, "By itself").

kuhy, 2026-12-23: "notes that go to the same card should be merged in todo too". The board shows a repo as one
card, the todo app showed each note. One thread, started with the server, folds them with `migrate.plan` and
`migrate.move`. It leaves a pair for a later tick while

- either note changed in the last `QUIET` s: kuhy may still be typing (the todo app saves each keystroke). A
  new count on a ticket's `Seen:` line is no such change;
- a headless turn or drive of the card uses its part keys (`Scheduler.foldable`). A terminal session may run:
  its run learns the new keys (`Scheduler.rekey`), so nothing is typed into it twice.

A refusal of the todo app is logged and asked again after a wait that doubles up to an hour.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import TYPE_CHECKING, Protocol

from todoimpl.errors.ticket import SEEN
from todoimpl.todo_mcp.model import BODY_TTL, TodoError

from . import migrate
from .ids import repo_card_id

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from todoimpl.todo_mcp.client import TodoClient
    from todoimpl.todo_mcp.model import Task

log = logging.getLogger("todoimpl.repotask.automerge")
INTERVAL = 30.0
QUIET = 300.0
FIRST_DELAY = 60.0
MAX_DELAY = 3600.0


class Runs(Protocol):
    """What the loop asks of the Scheduler."""

    def foldable(self, card: str) -> bool:
        """Say whether nothing uses the card's part keys right now."""
        ...

    def rekey(self, card: str, moved: dict[str, str]) -> None:
        """Give the card's run the new keys of the parts that moved."""
        ...


def _text(note: Task) -> str:
    """Return what a person edits in a note: all of it but the counts of its tickets."""
    return "\n".join([note.title, *(line for line in note.body.split("\n") if not SEEN.match(line))])


class OneNote:
    """One thread; `tick()` is the testable step."""

    def __init__(  # noqa: PLR0913 - the todo app, the runs, the root and the clock, all injectable
        self,
        client: TodoClient,
        runs: Runs,
        root: Path,
        *,
        wrote: Callable[[], None] = lambda: None,
        clock: Callable[[], float] = time.time,
        interval: float = INTERVAL,
    ) -> None:
        """Nothing runs until tick() or start(); `wrote` is told after each fold."""
        self.client, self.runs, self.root = client, runs, root
        self.wrote, self.clock, self.interval = wrote, clock, interval
        self._seen: dict[str, tuple[str, float]] = {}  # note id8 -> its text, since when
        self._retry: dict[str, tuple[float, float]] = {}  # source id8 -> (not before, last delay)
        self._stop = threading.Event()

    def start(self) -> None:
        """Start the thread."""
        threading.Thread(target=self._loop, name="one-note", daemon=True).start()

    def stop(self) -> None:
        """Stop after the current tick."""
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except TodoError as exc:
                log.warning("the todo app gave no notes to fold (%s)", exc)
            except Exception:
                log.exception("folding a repo's notes failed")
            self._stop.wait(self.interval)

    def tick(self) -> list[str]:
        """Fold every pair that is ready; return the ids of the notes that closed."""
        now = self.clock()
        notes = self.client.list_tasks(full=True, max_age=BODY_TTL)
        self._look(notes, now)
        folded: list[str] = []
        for one in migrate.plan(notes, self.root):
            for source in one.sources:
                if self._ready(one, source, now) and self._fold(one, source, now):
                    folded.append(source)
        return folded

    def _look(self, notes: list[Task], now: float) -> None:
        """Remember since when each open note reads as it does."""
        seen = {}
        for note in notes:
            text, was = _text(note), self._seen.get(note.id[:8])
            seen[note.id[:8]] = was if was is not None and was[0] == text else (text, now)
        self._seen = seen
        self._retry = {key: row for key, row in self._retry.items() if key in seen}

    def _ready(self, one: migrate.RepoPlan, source: str, now: float) -> bool:
        if self._retry.get(source, (0.0, 0.0))[0] > now:
            return False
        if any(now - self._seen[note][1] < QUIET for note in (source, one.target)):
            return False
        return self.runs.foldable(repo_card_id(one.repo))

    def _fold(self, one: migrate.RepoPlan, source: str, now: float) -> bool:
        card = repo_card_id(one.repo)
        try:
            migrate.move(
                self.client, one, source,
                unchanged=lambda note: _text(note) == self._seen[note.id[:8]][0],
                rekey=lambda moved: self.runs.rekey(card, moved),
            )  # fmt: skip
        except TodoError as exc:
            delay = min(self._retry.get(source, (0.0, FIRST_DELAY / 2))[1] * 2, MAX_DELAY)
            self._retry[source] = (now + delay, delay)
            log.warning("folding %s into %s failed (%s); retry in %d s", source, one.target, exc, delay)
            return False
        # The loop's own write is no edit of kuhy's: the repo's next note need not wait for it.
        self._seen[one.target] = (_text(self.client.get_task(one.target)), self._seen[one.target][1])
        self._retry.pop(source, None)
        log.info("%s: folded note %s into %s", one.repo, source, one.target)
        self.wrote()
        return True
