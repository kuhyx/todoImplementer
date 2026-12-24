"""The last good answer of a polled GET, so a page never waits on a slow build (kuhy: a load takes 1 s at most).

Each `get` starts a build, or joins the one that runs, and waits `PATIENCE` for it. A build that takes longer
goes on in the background and the caller gets the previous answer at once. After a write (`wrote`) only a build
that began after it counts as new, and the caller waits up to `AFTER_WRITE` for that one. A first answer with
nothing kept waits for its build, unless `store` holds the answer of the server before this one.

An open page, a second page and the relay share a build: with `share` one younger than that many seconds serves
them all unless a click came in since. `held` lets a page wait on the server for something new (kuhy, 2026-12-24:
"optimize network requests it gets as much as possible").
"""

from __future__ import annotations

import contextlib
import json
import threading
import time
from typing import TYPE_CHECKING

from todoimpl import atomic

from .pack import tag_of, tagged
from .reply import Reply, json_reply

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

PATIENCE = 0.15
AFTER_WRITE = 0.8
SHARE = 2.0  # the live server's `share`
HOLD_PACE = 3.0  # a held read has a new build made this often
STORE_EVERY = 30.0
OK = 200


class Kept:
    """One GET's answer: built single-flight, handed out stale rather than late."""

    def __init__(
        self,
        build: Callable[[], Reply],
        store: Path | None = None,
        *,
        version: str | None = None,
        share: float = 0.0,
    ) -> None:
        """`build` never raises (the routes' `_guard`); `store` keeps the last good body across restarts.

        `version` is this server's build id: it replaces the `build` field of a body the last server stored.
        A build at most `share` s old is handed out again.
        """
        self._build, self._store, self._version, self._share = build, store, version, share
        self._cond = threading.Condition()
        self._reply = self._stored()
        self._writes = 0  # clicks so far
        self._running: int | None = None  # the click count the running build began at
        self._done = 0  # finished builds
        self._seen = 0  # the click count the kept answer knows
        self._stored_at = 0.0
        self._ended = 0.0  # when the last build finished

    def _stored(self) -> Reply | None:
        if self._store is None:
            return None
        with contextlib.suppress(OSError, ValueError):
            body = json.loads(self._store.read_bytes())
            if self._version is not None and "build" in body:
                body["build"] = self._version
            return tagged(json_reply(body))
        return None

    def wrote(self) -> None:
        """Something changed through a click: a build that began before now is old."""
        with self._cond:
            self._writes += 1
            self._cond.notify_all()  # a held read has it built now

    def built(self) -> Reply:
        """Return `get`, but never the last server's answer: the first call waits for a build (the relay's)."""
        with self._cond:
            if not self._done:
                self._start()
                self._cond.wait_for(lambda: self._done > 0)
        return self.get()

    def get(self) -> Reply:
        """Return the newest answer the wait allows."""
        with self._cond:
            want, before = self._writes, self._done
            young = before and time.monotonic() - self._ended < self._share
            if self._reply is not None and young and self._seen >= want:
                return self._reply
            self._start()
            limit = PATIENCE if self._seen >= want else AFTER_WRITE

            def fresh() -> bool:
                return self._done > before and self._seen >= want

            self._cond.wait_for(fresh, None if self._reply is None else limit)
            assert self._reply is not None  # noqa: S101 - fresh() is only true after a build
            return self._reply

    def glance(self) -> Reply | None:
        """Return the answer at hand without a wait and have a new one built; None while there is none."""
        with self._cond:
            if self._reply is None or time.monotonic() - self._ended >= self._share:
                self._start()
            return self._reply

    def held(self, tag: str, wait: float) -> Reply:
        """Return the first answer whose ETag is not `tag`, or after `wait` s the one there is."""
        end = time.monotonic() + wait

        def news() -> bool:
            return self._seen < self._writes or self._reply is None or tag_of(self._reply) != tag

        while True:
            reply = self.get()
            left = end - time.monotonic()
            if tag_of(reply) != tag or left <= 0:
                return reply
            with self._cond:
                self._cond.wait_for(news, min(HOLD_PACE, left))

    def _start(self) -> None:
        """Run a build unless one runs (call with the lock held)."""
        if self._running is None:
            self._running = self._writes
            threading.Thread(target=self._run, name="kept-build", daemon=True).start()

    def _run(self) -> None:
        reply = tagged(self._build())
        with self._cond:
            if self._reply is not None and tag_of(reply) is not None and tag_of(reply) == tag_of(self._reply):
                reply = self._reply  # the same content: a client that holds it gets a 304, nothing is packed again
            self._reply, self._seen = reply, self._running or 0
            self._running = None
            self._done += 1
            self._ended = time.monotonic()
            if self._seen < self._writes:  # a click came in while it was built
                self._start()
            self._cond.notify_all()
        self._save(reply)

    def _save(self, reply: Reply) -> None:
        now = time.monotonic()
        if (
            self._store is None
            or reply.status != OK
            or (self._stored_at and now - self._stored_at < STORE_EVERY)
        ):
            return
        self._stored_at = now
        with contextlib.suppress(OSError):
            atomic.write_bytes(self._store, reply.body, durable=False)
