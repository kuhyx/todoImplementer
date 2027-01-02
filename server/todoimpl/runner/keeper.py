"""Keeps one Dart program of `packages/` running beside the server.

The program ends with its stdin, so it never outlives the server. It also ends when a newer build of it took
its place, and starts again here. While there is no program, or it cannot stay up, its Python twin does the
work. The two never run at the same time.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from typing import TYPE_CHECKING, Protocol

from todoimpl.runner import dartside

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

log = logging.getLogger("todoimpl.runner")
RETRY_S = 10.0  # between two looks for the program while the twin works
SHORT_S = 20.0  # a run that ended sooner did not stay up
TRIES = 3  # so many short runs in a row: the twin takes over


class Twin(Protocol):
    """The Python half. `stop` comes back only when it does nothing any more."""

    def start(self) -> None:
        """Begin in a thread of its own."""

    def stop(self) -> None:
        """End, and wait for the end."""


class Keeper:
    """Runs the program, or a twin that `python` makes. A subclass names the program and hears its lines."""

    package: str
    name: str

    def __init__(self, root: Path, python: Callable[[], Twin], retry: float = RETRY_S) -> None:
        """`root` is the run root that the program gets."""
        self._root, self._python, self._retry = root, python, retry
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._process: subprocess.Popen[str] | None = None

    def greeting(self) -> str:
        """Return what the program reads first."""
        return ""

    def tell(self, line: str) -> None:
        """Do what a line of the program says; what it raises is logged."""

    def start(self) -> None:
        """Start the daemon thread (idempotent)."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name=self.name, daemon=True)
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
            path = dartside.program(self.package, self.name)
            build = _build(path)
            if path is None or (short >= TRIES and build == failed):
                self._twin_works(build)
                continue
            began = time.monotonic()
            self._run(path)
            short = short + 1 if time.monotonic() - began < SHORT_S else 0
            failed = build
            if short:
                self._stop.wait(min(self._retry, 1.0))

    def _twin_works(self, build: int | None) -> None:
        """Work in Python until there is another build of the program than this one."""
        twin = self._python()
        twin.start()
        while not self._stop.wait(self._retry):
            now = _build(dartside.program(self.package, self.name))
            if now not in (None, build):
                break
        twin.stop()

    def _run(self, path: Path) -> None:
        env = {**os.environ, "TODOIMPL_HOME": str(self._root)}
        pipe = subprocess.PIPE
        try:
            process = subprocess.Popen(  # noqa: S603 - our own program
                [str(path)], env=env, stdin=pipe, stdout=pipe, text=True
            )
        except OSError as exc:
            log.warning("%s did not start: %s", self.name, exc)
            return
        try:
            self._process = process
            if self._stop.is_set():
                process.terminate()
            self._greet(process)
            for line in process.stdout or ():
                try:
                    self.tell(line)
                except Exception:  # one bad line must not end the program
                    log.exception("%s said %r", self.name, line)
        finally:
            _end(process)
            self._process = None
        if process.returncode != 0 and not self._stop.is_set():
            log.warning("%s ended with %s", self.name, process.returncode)

    def _greet(self, process: subprocess.Popen[str]) -> None:
        if process.stdin is None or not (words := self.greeting()):
            return
        try:
            process.stdin.write(words)
            process.stdin.flush()
        except OSError as exc:  # it ended already
            log.warning("%s did not listen: %s", self.name, exc)


def _end(process: subprocess.Popen[str]) -> None:
    for pipe in (process.stdin, process.stdout):
        try:
            if pipe is not None:
                pipe.close()
        except OSError:  # a greeting that it never read
            log.debug("a pipe was closed before")
    process.wait()


def _build(path: Path | None) -> int | None:
    """Return which build of the program is there."""
    try:
        return None if path is None else path.stat().st_ino
    except OSError:
        return None
