"""Keeps the Dart watcher of the builds running (`packages/board`, `bin/watch_builds.dart`) by `keeper.py`."""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from todoimpl.runner.disktmp import Sweeper
from todoimpl.runner.keeper import RETRY_S, Keeper, Twin

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path



class _Both:
    """The ceiling and the sweep of the temp folders: the program does the work of the two."""

    def __init__(self, ceiling: Twin, sweeper: Twin) -> None:
        self._halves = (ceiling, sweeper)

    def start(self) -> None:
        for half in self._halves:
            half.start()

    def stop(self) -> None:
        for half in self._halves:
            half.stop()


class BuildWatch(Keeper):
    """Runs the program, or a ceiling that `python` makes together with the sweep."""

    package, name = "board", "watch_builds"

    def __init__(
        self,
        sink: object,
        root: Path,
        python: Callable[[], Twin],
        retry: float = RETRY_S,
        sweeper: Callable[[], Twin] = Sweeper,
    ) -> None:
        """`sink` is the scheduler: its `bus` (if any) tells the card of a build that lost its slot."""
        super().__init__(root, lambda: _Both(python(), sweeper()), retry)
        self._sink = sink

    def tell(self, line: str) -> None:
        """Show the line of a cut build on its card."""
        cut = json.loads(line)
        event = {"type": "activity", "at": time.time(), "kind": "system", "tool": None}
        if (bus := getattr(self._sink, "bus", None)) is not None:
            bus.publish(cut["card"], event | {"text": cut["text"]})
