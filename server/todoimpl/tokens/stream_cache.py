"""The session ids of each run's streams, kept between requests.

The run root held 4605 streams and 5.5 GB on 2026-12-24, and `/api/tokens/items` parsed all of them on every
request (over 100 s). A stream only grows, so a file whose size and mtime did not move is not opened again,
and a grown one is read from where the last complete line ended. The index is saved, so a restart reads
nothing twice either.
"""

from __future__ import annotations

import contextlib
import json
import threading
from typing import TYPE_CHECKING, Any

from todoimpl import atomic

if TYPE_CHECKING:
    from pathlib import Path

_MARK = b'"result"'  # a line without it cannot be a result event, so it is not parsed


def _result_session(line: bytes) -> str | None:
    if _MARK not in line:
        return None
    try:
        event = json.loads(line.decode("utf-8", "replace"))
    except ValueError:
        return None
    if not isinstance(event, dict) or event.get("type") != "result":
        return None
    sid = event.get("session_id")
    return sid if isinstance(sid, str) and sid else None


class StreamCache:
    """`path -> [size, mtime_ns, read up to, session ids]`, saved as JSON at `store`."""

    def __init__(self, store: Path) -> None:
        """Load what the last server saved; a missing or broken file is an empty index."""
        self._store = store
        self._lock = threading.Lock()
        self._rows: dict[str, list[Any]] = {}
        self._dirty = False
        with contextlib.suppress(OSError, ValueError):
            loaded = json.loads(store.read_bytes())
            if isinstance(loaded, dict):
                self._rows = loaded

    def sessions(self, stream: Path) -> list[str]:
        """Return the session ids of a stream's result events, first seen first."""
        stat = stream.stat()
        key = str(stream)
        with self._lock:
            row = self._rows.get(key)
        if row is not None and row[0] == stat.st_size and row[1] == stat.st_mtime_ns:
            return list(row[3])
        offset, ids = 0, {}
        if row is not None and stat.st_size > row[0]:
            offset, ids = row[2], dict.fromkeys(row[3])
        with stream.open("rb") as handle:
            handle.seek(offset)
            for line in handle:
                if (sid := _result_session(line)) is not None:
                    ids[sid] = None
                if line.endswith(b"\n"):
                    offset += len(line)
        with self._lock:
            self._rows[key] = [stat.st_size, stat.st_mtime_ns, offset, list(ids)]
            self._dirty = True
        return list(ids)

    def save(self) -> None:
        """Write the index when a stream was read since the last save."""
        with self._lock:
            if not self._dirty:
                return
            self._dirty = False
            data = json.dumps(self._rows, separators=(",", ":")).encode()
        with contextlib.suppress(OSError):
            self._store.parent.mkdir(parents=True, exist_ok=True)
            atomic.write_bytes(self._store, data, durable=False)
