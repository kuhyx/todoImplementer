"""Keeps the Dart watcher of the builds running (`packages/board`, `bin/watch_builds.dart`) by `keeper.py`."""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from todoimpl.runner.keeper import RETRY_S, Keeper

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from todoimpl.runner.holdceiling import Ceiling


class BuildWatch(Keeper):
    """Runs the program, or a ceiling that `python` makes."""

    package, name = "board", "watch_builds"

    def __init__(
        self, sink: object, root: Path, python: Callable[[], Ceiling], retry: float = RETRY_S
    ) -> None:
        """`sink` is the scheduler: its `bus` (if any) tells the card of a build that lost its slot."""
        super().__init__(root, python, retry)
        self._sink = sink

    def tell(self, line: str) -> None:
        """Show the line of a cut build on its card."""
        cut = json.loads(line)
        event = {"type": "activity", "at": time.time(), "kind": "system", "tool": None}
        if (bus := getattr(self._sink, "bus", None)) is not None:
            bus.publish(cut["card"], event | {"text": cut["text"]})
