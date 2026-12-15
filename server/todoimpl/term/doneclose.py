"""Close a terminal card when kuhy types "yes we are done" into its session (term/doneword.py, kuhy 2026-12-15).

The status hook stamps `done_word_at` in the card's `term.json` on that prompt (and clears it on any other).
Every `EVERY` seconds this loop finds a card at stage `term` carrying the stamp and runs Done manually on it,
the same path as his Done click: the notes close, the run rests and its tmux session ends. A close that fails
is logged and not tried again for the same stamp, so a refusal never loops.
"""

from __future__ import annotations

import json
import logging
import threading
from typing import TYPE_CHECKING

from . import doneword, watch

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

log = logging.getLogger("todoimpl.term")
EVERY = 3.0


def stamp(run_dir: Path) -> float | None:
    """Return when kuhy typed the words into this card's session, None when its last prompt was something else."""
    try:
        data = json.loads((run_dir / "term.json").read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    at = data.get(doneword.KEY) if isinstance(data, dict) else None
    return float(at) if isinstance(at, int | float) else None


class DoneWords:
    """The loop: a card whose session heard the words is closed as Done manually."""

    def __init__(self, root: Path, close: Callable[[str], None], every: float = EVERY) -> None:
        """`close(card)` runs Done manually; it raises when the board refuses."""
        self.root, self._close, self._every = root, close, every
        self._tried: set[tuple[str, float]] = set()
        self._stop = threading.Event()

    def tick(self) -> list[str]:
        """Close every card that heard the words; return the ones closed."""
        closed = []
        for card in watch.cards(self.root):
            at = stamp(self.root / card)
            if at is None or (card, at) in self._tried:
                continue
            self._tried.add((card, at))
            try:
                self._close(card)
            except Exception:
                log.exception("'yes we are done' could not close %s", card)
                continue
            log.info("'yes we are done': closed %s", card)
            closed.append(card)
        return closed

    def start(self) -> threading.Thread:
        """Start the loop on its own daemon thread."""

        def loop() -> None:
            while not self._stop.wait(self._every):
                try:
                    self.tick()
                except Exception:
                    log.exception("done-words loop failed")

        thread = threading.Thread(target=loop, name="term-done-words", daemon=True)
        thread.start()
        return thread

    def stop(self) -> None:
        """End the loop after its current tick."""
        self._stop.set()
