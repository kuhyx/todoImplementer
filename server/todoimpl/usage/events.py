"""Tolerant readers for a run's `*.stream.jsonl` files (claude -p --output-format stream-json)."""

from __future__ import annotations

import contextlib
import json
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from todoimpl import atomic, fastjson

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

MEMO_MAX = 100_000  # T2689: three tags per stream; 4604 live streams overflowed 8192 and reread 5.4 GB a poll
_MEMO: dict[tuple[str, Path], tuple[tuple[int, int], Any]] = {}
STORE = "usage-memo.json"  # the memo on disk: a restart reread 5.5 GB for 4 minutes and served no page
SAVE_EVERY = 600.0  # live streams change all the time; losing their last entries costs one reread each
SAVE_MISSES = 200  # this many new entries are worth a write at once
_restored: set[Path] = set()
_unsaved = {"misses": 0, "at": 0.0}


def per_file[T](tag: str, path: Path, fold: Callable[[Path], T]) -> T:
    """Return `fold(path)`, recomputed only when the file's mtime or size changed (T1910).

    /api/usage folds every stream of every run; a finished stream never changes, so it is read once.
    Callers must keep `fold` pure and its result immutable.
    """
    info = path.stat()
    sig = (info.st_mtime_ns, info.st_size)
    hit = _MEMO.get((tag, path))
    if hit is not None and hit[0] == sig:
        _MEMO[tag, path] = _MEMO.pop((tag, path))  # newest last: eviction takes the least recently used
        return hit[1]  # type: ignore[no-any-return]
    value = fold(path)
    _unsaved["misses"] += 1
    _MEMO.pop((tag, path), None)
    if len(_MEMO) >= MEMO_MAX:
        _make_room()
    _MEMO[tag, path] = (sig, value)
    return value


def _make_room() -> None:
    """Drop the entries of files that are gone, else the least recently used one (T2689).

    Clearing the whole memo when full made every later read a miss once the live streams outnumbered it.
    """
    for key in [key for key in _MEMO if not key[1].exists()]:
        del _MEMO[key]
    while len(_MEMO) >= MEMO_MAX:
        del _MEMO[next(iter(_MEMO))]


def restore(root: Path) -> None:
    """Fill the memo from `<root>/usage-memo.json`, once per root; a missing or broken file is a cold start."""
    if root in _restored:
        return
    _restored.add(root)
    _unsaved["at"] = time.monotonic()
    try:
        rows = fastjson.loads((root / STORE).read_bytes())
        found = {(tag, root / rel): ((mtime, size), value) for tag, rel, mtime, size, value in rows}
    except OSError, ValueError, TypeError:
        return
    for key, entry in found.items():
        _MEMO.setdefault(key, entry)


def keep(root: Path) -> None:
    """Write the memo beside the runs when enough of it is new; a failed write only costs a reread."""
    now = time.monotonic()
    if not _unsaved["misses"] or (_unsaved["misses"] < SAVE_MISSES and now - _unsaved["at"] < SAVE_EVERY):
        return
    _unsaved.update(misses=0, at=now)
    rows = [
        (tag, os.path.relpath(path, root), *sig, value)
        for (tag, path), (sig, value) in list(_MEMO.items())
        if path.is_relative_to(root)
    ]
    with contextlib.suppress(OSError):
        atomic.write_text(root / STORE, json.dumps(rows, separators=(",", ":")), durable=False)


_LISTED: dict[Path, tuple[int, list[Path]]] = {}  # run dir -> (its mtime_ns, its streams)
SETTLED_NS = 2_000_000_000  # a dir written to this recently may get another file within the same clock tick


def stream_files(run_dir: Path) -> list[Path]:
    """Stream files of one run, name-sorted (plan before implement is not implied).

    A dir's own time moves when a file comes or goes, so a dir at rest is listed once.
    """
    try:
        changed = run_dir.stat().st_mtime_ns
    except OSError:
        return []
    hit = _LISTED.get(run_dir)
    if hit is None or hit[0] != changed:
        hit = (changed, sorted(run_dir.glob("*.stream.jsonl")))
        if time.time_ns() - changed > SETTLED_NS:
            _LISTED[run_dir] = hit
    return list(hit[1])


def iter_events(path: Path, needle: bytes = b"") -> Iterator[dict[str, Any]]:
    """Yield every JSON-object line; blank, torn or non-object lines are skipped.

    A live session appends to the file, so the last line may be half-written. With `needle` only the lines
    holding those bytes are parsed: a stream has a handful of them among megabytes of messages.
    """
    try:
        raw = path.read_bytes()
    except OSError:
        return
    at = 0
    while (hit := raw.find(needle, at)) >= 0 and at < len(raw):
        start = raw.rfind(b"\n", at, hit) + 1 or at
        end = raw.find(b"\n", hit)
        end = len(raw) if end < 0 else end
        at = end + 1
        try:
            obj = json.loads(raw[start:end].decode("utf-8", "replace"))
        except ValueError:
            continue
        if isinstance(obj, dict):
            yield obj
