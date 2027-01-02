"""The Dart twin of the ticket half of a tick (`packages/board`, `bin/errors_tick.dart`).

It tells the sources what is fixed and keeps one ticket per open error on the automatic note. The server
starts the cards itself: that half asks the gate and the scheduler.
"""

from __future__ import annotations

import logging
import os
import subprocess
from typing import TYPE_CHECKING

from todoimpl.runner import dartside

if TYPE_CHECKING:
    from pathlib import Path

log = logging.getLogger("todoimpl.errors")
LIMIT_S = 300.0  # its own calls end after 30 to 120 s each; the next tick goes on where it stopped


def find() -> Path | None:
    """Return the built program, None when the Python half has to run."""
    return dartside.program("board", "errors_tick")


def run(path: Path, root: Path, limit: float = LIMIT_S) -> bool:
    """Run the program once on this run root; say whether it did its work. Its lines go to the journal."""
    env = {**os.environ, "TODOIMPL_HOME": str(root)}
    try:
        done = subprocess.run([str(path)], env=env, timeout=limit, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("errors_tick did not end: %s", exc)
        return False
    if done.returncode != 0:
        log.warning("errors_tick ended with %s", done.returncode)
    return done.returncode == 0
