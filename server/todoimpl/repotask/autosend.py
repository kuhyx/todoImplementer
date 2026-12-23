"""A part written in the todo app goes into the card's running session by itself (DOCS-term.md, "New parts").

kuhy, 2026-12-23 (21b9c44a-0): two asks he wrote in the todo app stood on their cards as "working" while the
sessions had never been told; only the board's own ways to add a part press Start. One thread, started with the
server, sends each new part once it has read the same for `QUIET` s (the todo app saves each keystroke).
"""

from __future__ import annotations

import logging
import threading
import time
from typing import TYPE_CHECKING, Protocol

from todoimpl.runner.scheduler import RunnerError
from todoimpl.term import parts as term_parts
from todoimpl.term import watch
from todoimpl.todo_mcp.model import TodoError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path

    from todoimpl.service.cards import CardTask

    from .model import Part

log = logging.getLogger("todoimpl.repotask.autosend")
INTERVAL = 30.0
QUIET = 300.0


class Sender(Protocol):
    """What the loop asks of the Scheduler."""

    def send_new(self, task: CardTask, quiet: Callable[[Part], bool]) -> list[str]:
        """Send the card's new parts when all are quiet and its session takes typing."""
        ...


class NewParts:
    """One thread; `tick()` is the testable step."""

    def __init__(
        self,
        runs: Sender,
        root: Path,
        cards: Callable[[], Iterable[CardTask]],
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """Nothing runs until tick() or start(); `cards` gives the board's cards as last read."""
        self.runs, self.root, self.cards, self.clock = runs, root, cards, clock
        self._since: dict[tuple[str, str], float] = {}  # (card, digest of a new part's text) -> first seen
        self._stop = threading.Event()

    def start(self) -> None:
        """Start the thread."""
        threading.Thread(target=self._loop, name="new-parts", daemon=True).start()

    def stop(self) -> None:
        """Stop after the current tick."""
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("looking for new parts failed")
            self._stop.wait(INTERVAL)

    def tick(self) -> dict[str, list[str]]:
        """Send what is ready; return the part keys sent per card."""
        now, seen, sent = self.clock(), dict[tuple[str, str], float](), dict[str, list[str]]()

        def quiet(card: str, part: Part) -> bool:
            key = (card, term_parts.digest(part))
            seen[key] = self._since.get(key, now)
            return now - seen[key] >= QUIET

        running = set(watch.cards(self.root))
        for task in [task for task in self.cards() if task.id in running]:
            card = task.id
            try:
                keys = self.runs.send_new(task, lambda part, card=card: quiet(card, part))
            except (RunnerError, TodoError) as exc:
                log.warning("the new parts of %s did not reach its session (%s)", card, exc)
            except Exception:
                log.exception("sending the new parts of %s failed", card)
            else:
                if keys:
                    sent[card] = keys
                    log.info("%s: sent the new parts %s into its session", card, ", ".join(keys))
        self._since = seen
        return sent
