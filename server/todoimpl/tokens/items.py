"""Join todoImplementer runs (`<run_root>/<item id>/*.stream.jsonl` result events) to the token store."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable, Iterator
    from pathlib import Path

STREAM_SUFFIX = ".stream.jsonl"
STATE_FILE = "state.json"


@dataclass(frozen=True)
class SessionItem:
    """One claude session of one run, with its cost once the store has it."""

    session_id: str
    item_id: str
    repo: str
    stage: str
    usd: float = 0.0
    calls: int = 0
    ingested: bool = False


def _json_object(text: str) -> dict[str, Any] | None:
    try:
        loaded = json.loads(text)
    except ValueError:
        return None
    return loaded if isinstance(loaded, dict) else None


def _repo_of(run_dir: Path) -> str:
    try:
        state = _json_object((run_dir / STATE_FILE).read_text(encoding="utf-8"))
    except OSError:
        return ""
    repo = state.get("repo") if state else None
    return repo if isinstance(repo, str) else ""


def stream_sessions(stream: Path) -> list[str]:
    """Return the session ids of a stream's result events, first seen first."""
    found: dict[str, None] = {}
    with stream.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            event = _json_object(line)
            sid = event.get("session_id") if event else None
            if event and event.get("type") == "result" and isinstance(sid, str) and sid:
                found[sid] = None
    return list(found)


def stage_of(stream: Path) -> str:
    """Return the role part of ``<role>-<epoch>.stream.jsonl``."""
    return stream.name.removesuffix(STREAM_SUFFIX).rsplit("-", 1)[0]


def _run_sessions(run_root: Path, read: Callable[[Path], list[str]]) -> Iterator[tuple[str, str, str, str]]:
    for run_dir in sorted(p for p in run_root.glob("*") if p.is_dir()):
        repo = _repo_of(run_dir)
        for stream in sorted(run_dir.glob(f"*{STREAM_SUFFIX}")):
            for sid in read(stream):
                yield sid, run_dir.name, repo, stage_of(stream)


def costs(conn: sqlite3.Connection, ids: list[str]) -> dict[str, tuple[float, int]]:
    """Return `session id -> (usd, calls)` for the ids the store holds."""
    rows = conn.execute(
        "SELECT key, usd, calls FROM session_summary WHERE key IN (SELECT value FROM json_each(?))",
        (json.dumps(ids),),
    )
    return {key: (usd, calls) for key, usd, calls in rows}


def session_items(
    db: sqlite3.Connection, run_root: Path, read: Callable[[Path], list[str]] = stream_sessions
) -> list[SessionItem]:
    """Map each session under ``run_root`` to item, repo, stage and store cost (first stream wins)."""
    seen: dict[str, tuple[str, str, str]] = {}
    for sid, item, repo, stage in _run_sessions(run_root, read):
        seen.setdefault(sid, (item, repo, stage))
    priced = costs(db, list(seen))
    return [
        SessionItem(sid, item, repo, stage, *priced.get(sid, (0.0, 0)), ingested=sid in priced)
        for sid, (item, repo, stage) in seen.items()
    ]
