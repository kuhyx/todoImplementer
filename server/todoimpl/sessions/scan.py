"""Walk every project directory, re-reading only transcripts that changed.

The cache key is ``(mtime_ns, size)`` per path, so a warm scan costs one
``stat`` per file and nothing else. The live scanner keeps its cache in a file
across restarts (``scanstore.py``). The board asks every second, so its scan is `lazy`:
between two full walks (`WALK_EVERY` s) it looks only at folders that gained or lost a
file and at transcripts written in the last `RECENT` s. Only top-level ``*.jsonl`` files count:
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
WALK_EVERY = 10.0  # a lazy scan sees a write to an older transcript at most this late
RECENT = 2 * 86_400.0
_SUFFIX = ".jsonl"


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
        # The last walk: folder -> (its mtime_ns, its transcripts), of the projects dir it was made in.
        self._folders: dict[str, tuple[int, dict[str, _CacheKey]]] = {}
        self._walked: tuple[Path, float] | None = None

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
        self,
        projects: Path,
        keep: frozenset[str] = frozenset(),
        *,
        lazy: bool = False,
        more: tuple[Path, ...] = (),
    ) -> tuple[dict[str, parse.Session], int]:
        """Return interactive sessions by id (and the `keep` ids, headless too), and how many files were examined.

        A session id that appears in two project directories (a moved repo)
        keeps the most recently written transcript. `lazy` may be `WALK_EVERY` s
        behind on a transcript nobody wrote to for `RECENT` s. `more` names the projects dirs mirrored
        from the other devices (`devices.py`).
        """
        with self._lock:
            self._load()
            found: dict[str, parse.Session] = {}
            seen: set[str] = set()
            cache = self._cache
            for path, key in self._transcripts(projects, more, lazy=lazy):
                seen.add(path)
                if keep and path[path.rfind("/") + 1 : -len(_SUFFIX)] in keep:
                    session = self._read_kept(path, key)
                elif (hit := cache.get(path)) is not None and hit[0] == key:
                    session = hit[1]
                else:
                    session = self._read(path, key)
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

    def _transcripts(
        self, projects: Path, more: tuple[Path, ...] = (), *, lazy: bool
    ) -> list[tuple[str, _CacheKey]]:
        """List ``(path, (mtime_ns, size))`` for every top-level transcript (call with the lock held)."""
        now = time.monotonic()
        walked = self._walked
        full = not lazy or walked is None or walked[0] != projects or now - walked[1] >= WALK_EVERY
        if full:
            self._walked = (projects, now)
        old, self._folders = {} if full else self._folders, {}
        recent_ns = time.time_ns() - int(RECENT * 1e9)
        for folder in [found for place in (projects, *more) for found in _dirs(place)]:
            # One unreadable or vanishing project dir skips that dir, not the scan.
            try:
                changed = os.stat(folder).st_mtime_ns  # noqa: PTH116 - before the listing: a file added later shows
                last = old.get(folder)
                if last is None or last[0] != changed:
                    self._folders[folder] = (changed, _files(folder))
                    continue
                for path, key in last[1].items():
                    if key[0] >= recent_ns:
                        st = os.stat(path)  # noqa: PTH116
                        last[1][path] = (st.st_mtime_ns, st.st_size)
                self._folders[folder] = last
            except OSError:
                continue
        return [pair for _, files in self._folders.values() for pair in files.items()]


def _dirs(projects: Path) -> list[str]:
    try:
        with os.scandir(projects) as found:
            return [e.path for e in found if e.is_dir(follow_symlinks=False)]
    except OSError:
        return []


def _files(folder: str) -> dict[str, _CacheKey]:
    out: dict[str, _CacheKey] = {}
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.endswith(_SUFFIX) and entry.is_file():
                stat = entry.stat()
                out[entry.path] = (stat.st_mtime_ns, stat.st_size)
    return out
