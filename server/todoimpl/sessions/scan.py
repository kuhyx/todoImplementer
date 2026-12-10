"""Walk every project directory, re-reading only transcripts that changed.

The cache key is ``(mtime_ns, size)`` per path, so a warm scan costs one
``stat`` per file and nothing else. The live scanner keeps its cache in a file
across restarts (``scanstore.py``). Only top-level ``*.jsonl`` files count:
the ``<uuid>/`` subdirectories beside them hold subagent transcripts, which
are not sessions anyone resumes. A headless transcript is read only when its id is
one a phone or page turn started (`keep`, from `phonestore.py`); that parse is
cached in memory beside the main cache.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.sessions import parse, scanstore

if TYPE_CHECKING:
    from collections.abc import Callable

_CacheKey = tuple[int, int]


class Scanner:
    """An in-process cache of parsed transcripts, keyed by file version."""

    def __init__(self, store: Callable[[], Path] | None = None) -> None:
        """Start empty; `store` names the file the cache is kept in across restarts (`scanstore.py`)."""
        self._cache: dict[str, tuple[_CacheKey, parse.Session | None]] = {}
        self._kept: dict[str, tuple[_CacheKey, parse.Session | None]] = {}  # headless reads of `keep` ids
        # The HTTP server is threaded, and a resume mutation can race a GET.
        self._lock = threading.Lock()
        self._store = store
        self._loaded = store is None
        self._dirty = False
        self._saved_at = float("-inf")

    def _load(self) -> None:
        if not self._loaded and self._store is not None:
            self._loaded = True
            self._cache = scanstore.load(self._store()) | self._cache

    def _save(self) -> None:
        now = time.monotonic()
        if self._store is None or not self._dirty or now - self._saved_at < scanstore.SAVE_EVERY:
            return
        self._saved_at, self._dirty = now, False
        try:
            scanstore.save(self._store(), self._cache)
        except OSError:
            self._dirty = True  # a full or read-only disk: the memory cache still serves

    def _read(self, path: str, key: _CacheKey) -> parse.Session | None:
        """Return the cached parse for this file version, or parse it now."""
        cached = self._cache.get(path)
        if cached is not None and cached[0] == key:
            return cached[1]
        try:
            session = parse.read_session(Path(path))
        except OSError, ValueError:
            # Unreadable now is not unreadable forever: cache it against this
            # version only, so the next write retries it.
            session = None
        self._cache[path] = (key, session)
        self._dirty = True
        return session

    def _read_kept(self, path: str, key: _CacheKey) -> parse.Session | None:
        """Return the parse of a kept id's transcript, headless or not (memory cache only)."""
        cached = self._kept.get(path)
        if cached is not None and cached[0] == key:
            return cached[1]
        try:
            session = parse.read_session(Path(path), headless=True)
        except OSError, ValueError:
            session = None
        self._kept[path] = (key, session)
        return session

    def cached(self) -> list[str]:
        """Return the transcript paths this cache currently holds a parse for."""
        with self._lock:
            return list(self._cache)

    def forget(self, session_ids: set[str]) -> None:
        """Drop every cached transcript of these sessions, in memory only.

        The delete mutation calls this after moving the files away, so no
        reader is ever handed a session whose transcript is in the trash.
        """
        with self._lock:
            for path in [p for p in self._cache if Path(p).stem in session_ids]:
                del self._cache[path]
            for path in [p for p in self._kept if Path(p).stem in session_ids]:
                del self._kept[path]

    def scan(
        self, projects: Path, keep: frozenset[str] = frozenset()
    ) -> tuple[dict[str, parse.Session], int]:
        """Return interactive sessions by id (and the `keep` ids, headless too), and how many files were examined.

        A session id that appears in two project directories (a moved repo)
        keeps the most recently written transcript.
        """
        with self._lock:
            self._load()
            found: dict[str, parse.Session] = {}
            seen: set[str] = set()
            for path, key in _transcripts(projects):
                seen.add(path)
                kept = keep and Path(path).stem in keep
                session = self._read_kept(path, key) if kept else self._read(path, key)
                if session is None:
                    continue
                previous = found.get(session.id)
                if previous is None or previous.mtime_ns < session.mtime_ns:
                    found[session.id] = session
            for gone in self._cache.keys() - seen:
                del self._cache[gone]
                self._dirty = True
            for gone in self._kept.keys() - seen:
                del self._kept[gone]
            self._save()
            return found, len(seen)


def _transcripts(projects: Path) -> list[tuple[str, _CacheKey]]:
    """List ``(path, (mtime_ns, size))`` for every top-level transcript."""
    out: list[tuple[str, _CacheKey]] = []
    try:
        with os.scandir(projects) as found:
            folders = [e.path for e in found if e.is_dir(follow_symlinks=False)]
    except OSError:
        return out
    for folder in folders:
        # One unreadable or vanishing project dir skips that dir, not the scan.
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name.endswith(".jsonl") and entry.is_file():
                        stat = entry.stat()
                        out.append((entry.path, (stat.st_mtime_ns, stat.st_size)))
        except OSError:
            continue
    return out
