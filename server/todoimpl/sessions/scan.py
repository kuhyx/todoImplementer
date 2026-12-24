"""Walk every project directory, re-reading only transcripts that changed.

The cache key is ``(mtime_ns, size)`` per path, so a warm scan costs one
``stat`` per file and nothing else. The live scanner keeps its cache in a file
across restarts (``scanstore.py``). The board and the list ask every few seconds, so their scan is `lazy`: it
looks at every folder's own time, at the transcripts written in the last `FRESH` s and at those of the `hot`
sessions (a claude runs them, or a phone turn does: nobody else writes to an old one). The ones of the last
`RECENT` s are looked at each `WALK_EVERY` s, all of them each `FULL_EVERY` s. The sessions of a folder nothing
changed in are kept too: with 11,900 transcripts in 1,540 folders this took a quarter of the server's CPU
(kuhy, 2026-12-24: "as little ram and cpu as needed"). Only top-level ``*.jsonl`` files count:
the ``<uuid>/`` subdirectories beside them hold subagent transcripts, which
are not sessions anyone resumes. A headless transcript is read only when its id is
one a phone or page turn started (`keep`, from `phonestore.py`); that parse is
cached in memory beside the main cache.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.sessions import parse, scanstore

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

_CacheKey = tuple[int, int]
FRESH = 3 * 3600.0
WALK_EVERY = 10.0  # a lazy scan sees a write to a transcript of the last `RECENT` s at most this late
RECENT = 2 * 86_400.0
FULL_EVERY = 60.0  # and one to an older transcript
_SUFFIX = ".jsonl"


@dataclass(slots=True)
class _Folder:
    """One project folder as the last look saw it; `sessions` is None once a file in it changed."""

    changed: int  # its own mtime_ns: moves when a file comes or goes
    files: dict[str, _CacheKey]
    sessions: list[parse.Session] | None = None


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
        self._folders: dict[str, _Folder] = {}
        self._where: dict[str, set[str]] = {}  # session id -> the folders it was seen in
        self._keep: frozenset[str] = frozenset()  # of the last scan
        self._projects: Path | None = None  # the projects dir the folders are of
        self._full_at = self._walked_at = float("-inf")
        self._gone = False  # a file left since the caches were last swept

    def _load(self, store: Path | None) -> None:
        if not self._loaded and store is not None:
            self._loaded = True
            self._cache = scanstore.load(store) | self._cache

    def _save(self, store: Path | None) -> None:
        now = time.monotonic()
        if store is None or not self._dirty or now - self._saved_at < scanstore.SAVE_EVERY:
            return
        self._saved_at, self._dirty = now, False
        try:
            scanstore.save(store, self._cache)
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
            for folder in {f for sid in session_ids for f in self._where.get(sid, ())}:
                self._folders.pop(folder, None)  # listed again by the next scan

    def scan(
        self,
        projects: Path,
        keep: frozenset[str] = frozenset(),
        *,
        lazy: bool = False,
        more: tuple[Path, ...] = (),
        hot: Iterable[str] = (),
    ) -> tuple[dict[str, parse.Session], int]:
        """Return interactive sessions by id (and the `keep` ids, headless too), and how many files were examined.

        A session id that appears in two project directories (a moved repo)
        keeps the most recently written transcript. `lazy` may be `FULL_EVERY` s
        behind on an old transcript of no `hot` session. `more` names the projects dirs mirrored
        from the other devices (`devices.py`).
        """
        with self._lock:
            # Named before the scan: one that outlived its test wrote to the real HOME.
            store = self._store() if self._store is not None else None
            self._load(store)
            self._look(projects, more, lazy=lazy, hot=(*hot, *keep))
            if keep != self._keep:
                self._keep = keep
                for folder in self._folders.values():
                    folder.sessions = None
            found: dict[str, parse.Session] = {}
            for folder in self._folders.values():
                if folder.sessions is None:
                    folder.sessions = self._sessions(folder.files, keep)
                for session in folder.sessions:
                    previous = found.get(session.id)
                    if previous is None or previous.mtime_ns < session.mtime_ns:
                        found[session.id] = session
            if self._gone or not lazy:
                self._sweep()
            self._save(store)
            return found, sum(len(folder.files) for folder in self._folders.values())

    def _sessions(self, files: dict[str, _CacheKey], keep: frozenset[str]) -> list[parse.Session]:
        """Return the sessions of one folder's transcripts, from the caches where the file did not change."""
        out = []
        for path, key in files.items():
            if keep and _id(path) in keep:
                session = self._read_kept(path, key)
            else:
                session = self._read(path, key)
            if session is not None:
                out.append(session)
        return out

    def _sweep(self) -> None:
        """Drop the cached reads of files that left."""
        seen = {path for folder in self._folders.values() for path in folder.files}
        for gone in self._cache.keys() - seen:
            del self._cache[gone]
            self._dirty = True
        for gone in self._kept.keys() - seen:
            del self._kept[gone]
        self._gone = False

    def _look(
        self, projects: Path, more: tuple[Path, ...] = (), *, lazy: bool, hot: Iterable[str] = ()
    ) -> None:
        """Bring `_folders` up to what is on the disk (call with the lock held)."""
        now = time.monotonic()
        full = not lazy or self._projects != projects or now - self._full_at >= FULL_EVERY
        since = FRESH
        if full:
            self._projects, self._full_at, self._walked_at, self._gone = projects, now, now, True
        elif now - self._walked_at >= WALK_EVERY:
            self._walked_at, since = now, RECENT
        old, self._folders = self._folders, {}
        for path in [found for place in (projects, *more) for found in _dirs(place)]:
            # One unreadable or vanishing project dir skips that dir, not the scan.
            try:
                changed = os.stat(path).st_mtime_ns  # noqa: PTH116 - before the listing: a file added later shows
                last = old.get(path)
                if full or last is None or last.changed != changed:
                    self._folders[path] = self._listed(path, changed, last)
                else:
                    self._folders[path] = last
            except OSError:
                self._gone = True
        self._gone = self._gone or len(old.keys() - self._folders.keys()) > 0
        if not full:
            self._restat(time.time_ns() - int(since * 1e9), hot)

    def _listed(self, path: str, changed: int, last: _Folder | None) -> _Folder:
        """List one folder; its sessions stay when its files are the ones of the last look."""
        files = _files(path)
        if last is not None and last.files == files:
            last.changed = changed
            return last
        for name in files.keys() - (last.files.keys() if last is not None else ()):
            self._where.setdefault(_id(name), set()).add(path)
        self._gone = True
        return _Folder(changed, files)

    def _restat(self, since_ns: int, hot: Iterable[str]) -> None:
        """Look at the transcripts written after `since_ns` and at those of the `hot` sessions."""
        for folder in self._folders.values():
            for path, key in folder.files.items():
                if key[0] >= since_ns:
                    _stat(folder, path)
        for sid in hot:
            for place in self._where.get(sid, ()):
                folder, path = self._folders.get(place), f"{place}/{sid}{_SUFFIX}"
                if folder is not None and path in folder.files:
                    _stat(folder, path)


def _id(path: str) -> str:
    return path[path.rfind("/") + 1 : -len(_SUFFIX)]


def _stat(folder: _Folder, path: str) -> None:
    """Take over the file's version now; a file that just left goes with the folder's next listing."""
    try:
        st = os.stat(path)  # noqa: PTH116
    except OSError:
        return
    if (key := (st.st_mtime_ns, st.st_size)) != folder.files[path]:
        folder.files[path], folder.sessions = key, None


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
