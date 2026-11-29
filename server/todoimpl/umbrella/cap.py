"""How many child drives of a `Tier: free` umbrella work at once (T2625, T2627).

A drive whose turn is already in flight (adopted after a restart, or a cut Ship) never waits, but it still
counts: a restart once let three new drives start beside every adopted one, and each deploy added three more
(nine pi turns live under a cap of three).
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

POLL = 0.5  # seconds between cancel checks while a drive waits for a slot


class Cap:
    """A counting cap: `take` waits for a slot (unless forced), `give` frees it."""

    def __init__(self, limit: int) -> None:
        """Allow `limit` drives at once."""
        self.limit = limit
        self.busy = 0
        self._cond = threading.Condition()

    def take(self, cancelled: Callable[[], bool], *, force: bool = False) -> bool:
        """Take a slot (at once when `force`); False when `cancelled` says so first."""
        with self._cond:
            while not force and self.busy >= self.limit:
                if cancelled():
                    return False
                self._cond.wait(POLL)
            self.busy += 1
            return True

    def give(self) -> None:
        """Free a slot and wake one waiting drive."""
        with self._cond:
            self.busy -= 1
            self._cond.notify()
