"""Keeps the Dart watcher of the builds running (`packages/board`, `bin/watch_builds.dart`).

The program ends with its stdin, so it never outlives the server. It also ends when a newer build of it took
its place, and starts again here. While there is no program, or it cannot stay up, the Python half watches.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
import time
from typing import TYPE_CHECKING

from todoimpl.runner import dartside

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from todoimpl.runner.holdceiling import Ceiling

log = logging.getLogger("todoimpl.runner")
RETRY_S = 10.0  # between two looks for the program while the Python half watches
SHORT_S = 20.0  # a run that ended sooner did not stay up
TRIES = 3  # so many short runs in a row: the Python half takes over


class BuildWatch:
    """Runs the program, or a ceiling that `python` makes."""

    def __init__(
        self, sink: object, root: Path, python: Callable[[], Ceiling], retry: float = RETRY_S
    ) -> None:
        """`sink` is the scheduler: its `bus` (if any) tells the card of a build that lost its slot."""
        self._sink, self._root, self._python, self._retry = sink, root, python, retry
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._process: subprocess.Popen[str] | None = None

    def start(self) -> None:
        """Start the daemon thread (idempotent)."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="build-watch", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """End the program and the thread."""
        self._stop.set()
        if (process := self._process) is not None:
            process.terminate()
        if self._thread is not None:
            self._thread.join(5)

    def _loop(self) -> None:
        short, failed = 0, None  # the build of the program that did not stay up
        while not self._stop.is_set():
            path = dartside.program("board", "watch_builds")
            build = _build(path)
            if path is None or (short >= TRIES and build == failed):
                self._watch_here(build)
                continue
            began = time.monotonic()
            self._run(path)
            short = short + 1 if time.monotonic() - began < SHORT_S else 0
            failed = build
            if short:
                self._stop.wait(min(self._retry, 1.0))

    def _watch_here(self, build: int | None) -> None:
        """Watch in Python until there is another build of the program than this one."""
        ceiling = self._python()
        ceiling.start()
        while not self._stop.wait(self._retry):
            now = _build(dartside.program("board", "watch_builds"))
            if now not in (None, build):
                break
        ceiling.stop()

    def _run(self, path: Path) -> None:
        env = {**os.environ, "TODOIMPL_HOME": str(self._root)}
        pipe = subprocess.PIPE
        try:
            process = subprocess.Popen([str(path)], env=env, stdin=pipe, stdout=pipe, text=True)
        except OSError as exc:
            log.warning("watch_builds did not start: %s", exc)
            return
        with process:
            self._process = process
            if self._stop.is_set():
                process.terminate()
            for line in process.stdout or ():
                self._tell(line)
        self._process = None
        if process.returncode != 0 and not self._stop.is_set():
            log.warning("watch_builds ended with %s", process.returncode)

    def _tell(self, line: str) -> None:
        """Show the line of a cut build on its card."""
        bus = getattr(self._sink, "bus", None)
        try:
            cut = json.loads(line)
            event = {"type": "activity", "at": time.time(), "kind": "system", "tool": None}
            if bus is not None:
                bus.publish(cut["card"], event | {"text": cut["text"]})
        except Exception:  # one bad line must not stop the watch
            log.exception("watch_builds said %r", line)


def _build(path: Path | None) -> int | None:
    """Return which build of the program is there."""
    try:
        return None if path is None else path.stat().st_ino
    except OSError:
        return None
