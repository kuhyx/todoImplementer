"""The Backend while it is still being wired: the port opens first, so no page meets a closed port.

After a restart the first note fetch takes seconds. Until it is done the page's files and the last server's
board (`kept.py`) go out at once; a request that needs the real backend waits for it here.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

    from .backend import Backend


class Late:
    """Stands in for the Backend: any attribute of it waits until `load` has returned the real one.

    Its own names all say `load`: one the Backend has too would hide the Backend's (2026-12-23: a `start` here
    took every Start click, and each one was an `internal error`).
    """

    def __init__(self, load: Callable[[], Backend]) -> None:
        """`load` runs once, on the thread `start_loading` makes."""
        self._load = load
        self._there = threading.Event()
        self._backend: Backend | None = None
        self.load_failed: BaseException | None = None

    def start_loading(self, stop: Callable[[], None]) -> None:
        """Load the backend on its own thread; `stop` ends the server when that fails (`load_failed` says why)."""

        def run() -> None:
            try:
                self._backend = self._load()
            except BaseException as exc:  # noqa: BLE001 - `main` raises it again on its own thread
                self.load_failed = exc
            self._there.set()
            if self.load_failed is not None:
                stop()

        threading.Thread(target=run, name="backend", daemon=True).start()

    def loaded(self) -> Backend:
        """Return the real backend once it is there."""
        self._there.wait()
        if self._backend is None:
            msg = "the backend did not start"
            raise RuntimeError(msg) from self.load_failed
        return self._backend

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401 - whatever the backend has under that name
        """Hand out the real backend's attribute."""
        return getattr(self.loaded(), name)
