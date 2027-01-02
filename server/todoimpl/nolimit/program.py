"""The Dart twin of one tick (`packages/board`, `bin/nolimit_tick.dart`), and how the server holds it.

The program visits the next repo, then rebases the waiting cards. It asks nothing about the routes: it starts
its next step as long as its stdin is open. A server that stops or dies closes it too.
"""

from __future__ import annotations

import logging
import subprocess
from typing import TYPE_CHECKING

from todoimpl.runner import dartside

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

log = logging.getLogger("todoimpl.nolimit")
ASK_S = 5.0


def find() -> Path | None:
    """Return the built program, None when the Python tick has to run."""
    return dartside.program("board", "nolimit_tick")


def _ended(proc: subprocess.Popen[bytes], seconds: float) -> bool:
    try:
        proc.wait(seconds)
    except subprocess.TimeoutExpired:
        return False
    return True


def run(path: Path, still: Callable[[], bool], *, push: bool = True, ask: float = ASK_S) -> int:
    """Run the program while `still()` holds, then let it end after its step; return its exit code.

    Its report (one JSON line) goes to the server's journal.
    """
    command = [str(path), "--until-eof", *([] if push else ["--no-push"])]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as proc:
        while not _ended(proc, ask) and still():
            pass
    if proc.returncode != 0:
        log.warning("nolimit_tick ended with %s", proc.returncode)
    return proc.returncode
