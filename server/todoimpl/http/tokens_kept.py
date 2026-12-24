"""`/api/tokens` answered from the last build, rebuilt behind it (kuhy: statistics in 1 s).

One entry per (path, query). It is served as it is while the token store did not move and it is under
`FRESH_S` old; else a rebuild starts and the caller waits `PATIENCE` for it, then gets the old answer. Every
answer says `as_of` (when it was built) and `stale` (the store has moved since), so the app can show the age
and ask again. Unfiltered answers are saved under `store`, so a restart serves them at once. Nothing is built
unless asked for, except by `warm` for answers that do not exist yet.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, urlencode

from todoimpl import atomic
from todoimpl.tokens_api import db

from .reply import json_reply

if TYPE_CHECKING:
    from collections.abc import Callable
    from http import HTTPStatus

    from .reply import Reply

    Handle = Callable[[str, str], tuple[HTTPStatus, dict[str, Any]]]

FRESH_S = 60.0
PATIENCE = 0.2
ENTRIES = 32
OK = 200
_KEPT = ("/api/tokens", "/api/tokens/items", "/api/tokens/ab")
_PANEL = "/api/tokens/panel/"


def _whole(limit: int, *tables: str) -> str:
    return "&".join(f"t.{table}.limit={limit}" for table in tables)


_SPIKES = ("spikes", "expensive", "loops", "categories")
# What the app's tabs ask with no filter set (app/lib/ui/usage/views), the first pages included.
DEFAULTS = (
    ("/api/tokens", ""),
    (_PANEL + "overview", _whole(0, "daily", "weekly")),
    (_PANEL + "sessions", _whole(0, "sessions")),
    (_PANEL + "sessions", _whole(50, "sessions")),
    ("/api/tokens/items", ""),
    (_PANEL + "efficiency", _whole(0, "done", "commits", "estimate", "notes", "notes_weekly")),
    (_PANEL + "levers", _whole(0, "rows")),
    (_PANEL + "context", _whole(0, "files")),
    (_PANEL + "anomalies", _whole(0, *_SPIKES)),
    (_PANEL + "anomalies", _whole(50, *_SPIKES)),
    (_PANEL + "ab", ""),
)


def store_stamp() -> str:
    """Return what moves when the ingest writes the store: the mtimes of the database and its log."""
    stamps = []
    for name in (db.store_path(), db.store_path() + "-wal"):
        try:
            stamps.append(str(Path(name).stat().st_mtime_ns))
        except OSError:
            stamps.append("-")
    return ".".join(stamps)


@dataclass(frozen=True)
class _Entry:
    stamp: str
    as_of: float
    status: int
    body: dict[str, Any]

    def reply(self, *, stale: bool) -> Reply:
        if self.status != OK:
            return json_reply(self.body, self.status)
        return json_reply({**self.body, "as_of": self.as_of, "stale": stale}, self.status)


class TokensKept:
    """The tokens answers, built single-flight per key and handed out stale rather than late."""

    def __init__(self, handle: Handle, store: Path | None = None) -> None:
        """`handle(path, query)` builds one answer; `store` keeps the unfiltered ones across restarts."""
        self._handle, self._store = handle, store
        self._cond = threading.Condition()
        self._entries: OrderedDict[tuple[str, str], _Entry] = OrderedDict()
        self._last: dict[tuple[str, str], _Entry] = {}  # the newest build, failed ones too
        self._builds: dict[tuple[str, str], int] = {}  # finished builds
        self._running: set[tuple[str, str]] = set()

    def get(self, path: str, query: str) -> Reply:
        """Answer one GET; session drill-downs, files and the schema are always built anew."""
        if path not in _KEPT and not path.startswith(_PANEL):
            status, body = self._handle(path, query)
            return json_reply(body, int(status))
        key = (path, urlencode(sorted(parse_qsl(query, keep_blank_values=True))))
        stamp = store_stamp()
        with self._cond:
            entry = self._entry(key)
            if entry is not None and entry.stamp == stamp and time.time() - entry.as_of < FRESH_S:
                return entry.reply(stale=False)
            before = self._builds.get(key, 0)
            self._start(key)
            done = self._cond.wait_for(
                lambda: self._builds.get(key, 0) > before, None if entry is None else PATIENCE
            )
            if done and (entry is None or self._last[key].status == OK):
                return self._last[key].reply(stale=False)
            assert entry is not None  # noqa: S101 - with no entry the wait has no timeout
            return entry.reply(stale=entry.stamp != stamp)

    def warm(self) -> None:
        """Build, one at a time, each default answer that was never saved."""
        for path, query in DEFAULTS:
            key = (path, urlencode(sorted(parse_qsl(query))))
            with self._cond:
                if self._entry(key) is not None:
                    continue
                before = self._builds.get(key, 0)
                self._start(key)
                self._cond.wait_for(lambda: self._builds.get(key, 0) > before)  # noqa: B023 - used at once

    def _file(self, key: tuple[str, str]) -> Path | None:
        if self._store is None or any(not k.startswith("t.") for k, _ in parse_qsl(key[1])):
            return None
        return self._store / f"{hashlib.sha256('?'.join(key).encode()).hexdigest()[:24]}.json"

    def _entry(self, key: tuple[str, str]) -> _Entry | None:
        """Return the kept answer, read from disk the first time (call with the lock held)."""
        if key not in self._entries and (file := self._file(key)) is not None:
            with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
                saved = json.loads(file.read_bytes())
                self._put(key, _Entry(saved["stamp"], saved["as_of"], OK, saved["body"]))
        if key in self._entries:
            self._entries.move_to_end(key)
        return self._entries.get(key)

    def _put(self, key: tuple[str, str], entry: _Entry) -> None:
        self._entries[key] = entry
        self._entries.move_to_end(key)
        while len(self._entries) > ENTRIES:
            self._entries.popitem(last=False)

    def _start(self, key: tuple[str, str]) -> None:
        """Run a build of `key` unless one runs (call with the lock held)."""
        if key not in self._running:
            self._running.add(key)
            threading.Thread(target=self._run, args=(key,), name="tokens-build", daemon=True).start()

    def _run(self, key: tuple[str, str]) -> None:
        stamp, began = store_stamp(), time.time()
        try:
            status, body = self._handle(*key)
        except Exception:
            logging.getLogger("todoimpl.http").exception("tokens build failed")
            status, body = 500, {"error": {"code": "internal", "message": "internal error"}}
        entry = _Entry(stamp, began, int(status), body)
        with self._cond:
            self._running.discard(key)
            self._last[key] = entry
            while len(self._last) > ENTRIES:
                del self._last[next(iter(self._last))]
            self._builds[key] = self._builds.get(key, 0) + 1
            if entry.status == OK:
                self._put(key, entry)
            self._cond.notify_all()
        if entry.status == OK and (file := self._file(key)) is not None:
            with contextlib.suppress(OSError):
                file.parent.mkdir(parents=True, exist_ok=True)
                saved = {"stamp": stamp, "as_of": began, "body": body}
                atomic.write_bytes(file, json.dumps(saved, separators=(",", ":")).encode(), durable=False)
