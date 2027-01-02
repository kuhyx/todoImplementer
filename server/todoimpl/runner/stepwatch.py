"""Where a board check or ship step waits, shown on its card and written to events.jsonl (T2185).

`run_check` knows the queue time (before the lock or the light slot is its) and the run time apart, but
it has no card. A host (gate, deploy) installs a `Watch` in a context variable while it runs; `run_check`
finds it there. While a check queues, the card's line reads `⏳🔒 <holder> <HH:MM>` (the `waits_for` object
an idle turn's wait uses; `bgwait.holder` names the holder); when the check ends one event line records
both times. Umbrella round checks run in pool threads: they take a copy of the context.
"""

from __future__ import annotations

import contextvars
import threading
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable


class Watch:
    """What the checks of one drive queue on; the card shows the longest-waiting one."""

    def __init__(self, say: Callable[[str], None], show: Callable[[dict[str, Any] | None], None]) -> None:
        """`say` writes an activity line, `show` puts a wait on the card's line (None takes it off)."""
        self.say, self._show = say, show
        self._mutex = threading.Lock()
        self._waits: dict[int, dict[str, Any]] = {}

    def queued(self, key: int, wait: dict[str, Any]) -> None:
        """Show a queued check (the oldest, when several wait)."""
        with self._mutex:
            if self._waits.get(key) != wait:  # a poll that sees the same wait again changes nothing
                self._waits[key] = wait
                self._show(self._oldest())

    def started(self, key: int) -> None:
        """Take a check off the card once it has its lock (or never queued); show the next wait."""
        with self._mutex:
            if self._waits.pop(key, None) is not None:
                self._show(self._oldest())

    def _oldest(self) -> dict[str, Any] | None:
        waits = list(self._waits.values())
        return min(waits, key=lambda w: w.get("since") or 0.0) if waits else None


_WATCH: contextvars.ContextVar[Watch | None] = contextvars.ContextVar("todoimpl_stepwatch", default=None)


def current() -> Watch | None:
    """Return the watch of the drive this code runs in, None outside a drive."""
    return _WATCH.get()
