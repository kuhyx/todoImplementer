"""Refresh the token store: changed transcripts first, then every aux source.

Resumable by construction. Each pass walks changed files until its time budget
is spent (always at least one), commits, and exits :data:`EXIT_PENDING` if any
are left -- so a first backfill of months of transcripts is a handful of
sub-minute runs, and the systemd timer simply picks up where the last ended.

    python3 -m todoimpl.tokens.ingest            # one pass
    python3 -m todoimpl.tokens.ingest --budget 40
"""

from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from itertools import batched, repeat
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.tokens import (
    ab,
    aux,
    commits,
    context_files,
    efficiency,
    finalize,
    schema,
    store,
    survival,
    walk,
)
from todoimpl.tokens.audit import discover, history

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Generator

    from todoimpl.tokens.walk import FileFacts

    Changed = tuple[Path, tuple[int, float]]

ROOT = Path.home() / ".claude" / "projects"
DEFAULT_BUDGET = 40.0
# A longer pass holds a build slot past the board's 60 s (b756a362). The disk gives the many small pieces of cold
# transcripts at 100 MB/s, so no code re-reads all of them in one minute: a big backlog takes a few passes.
MAX_BUDGET = 45.0
# Files per commit: a pass that is killed (systemd's start timeout) loses at most this many.
BATCH_FILES = 200
# From this many changed files on, a pool reads them; fewer are not worth its start.
POOL_MIN_FILES = 100
POOL_WORKERS = 6
POOL_CHUNK = 8
EXIT_PENDING = 75  # EX_TEMPFAIL: run again to continue


@dataclass(frozen=True)
class Outcome:
    """What one pass did."""

    parsed: int
    finalized: int
    complete: bool


def _changed(conn: sqlite3.Connection, root: Path) -> list[Changed]:
    """Transcripts whose size or mtime differ from what the store last saw."""
    seen = {path: (size, mtime) for path, size, mtime in conn.execute("SELECT path, size, mtime FROM files")}
    out = []
    for pattern in discover.PATTERNS:
        for path in root.glob(pattern):
            try:
                stat = path.stat()
            except OSError:  # gone since the glob, or a dangling symlink: it was a 4-day outage (2026-12-14)
                continue
            now = (stat.st_size, stat.st_mtime)
            if seen.get(str(path)) != now:
                out.append((path, now))
    # Oldest first: a backfill lands history in order, and a live session
    # (newest mtime) is re-read last, closest to the pass's end.
    return sorted(out, key=lambda item: item[1][1])


def _read(todo: list[Changed], root: Path) -> Generator[tuple[Changed, FileFacts | None]]:
    """Each changed file with what it holds, in order (None: it is gone); a backlog is read by a few processes.

    One process needed 140 s for a re-read of 8719 files and held a build slot all that time (b756a362). The pool
    gets one batch at a time, so a pass that is out of time drops little work and the results never pile up.
    """
    if len(todo) < POOL_MIN_FILES:
        for item in todo:
            yield item, walk.walk_or_gone(item[0], root)
        return
    with ProcessPoolExecutor(max_workers=POOL_WORKERS) as pool:
        for batch in batched(todo, BATCH_FILES, strict=False):
            paths = [path for path, _ in batch]
            yield from zip(
                batch, pool.map(walk.walk_or_gone, paths, repeat(root), chunksize=POOL_CHUNK), strict=True
            )


def _settle(conn: sqlite3.Connection, mains: set[str]) -> None:
    """Rebuild the summaries of these main sessions and commit them with their rows."""
    for main_key in sorted(mains):
        finalize.refresh(conn, main_key)
    conn.commit()


def run(
    root: Path | None = None,
    db_path: Path | None = None,
    report_dir: Path | None = None,
    budget_s: float = DEFAULT_BUDGET,
) -> Outcome:
    """One resumable pass."""
    started = time.monotonic()
    deadline = started + budget_s
    report_dir = report_dir or history.REPORT_DIR
    root = root or ROOT
    conn = schema.connect(db_path or schema.db_path())
    try:
        todo = _changed(conn, root)
        mains: set[str] = set()
        pending: set[str] = set()
        parsed = gone = 0
        with closing(_read(todo, root)) as files:
            for (path, stat), facts in files:
                if facts is None:
                    gone += 1
                    continue
                store.write(conn, facts, str(path), stat)
                pending.add(facts.parent_session or facts.key)
                parsed += 1
                if parsed % BATCH_FILES == 0:
                    _settle(conn, pending)
                    mains |= pending
                    pending.clear()
                if time.monotonic() > deadline:
                    break
        _settle(conn, pending)
        mains |= pending
        complete = parsed + gone == len(todo)
        if complete:
            aux.snapshots(conn, report_dir)
            aux.lever_rows(conn, report_dir)
            aux.autopsy(conn)
            aux.activity_logs(conn, report_dir)
            commits.discover(conn)
            now = time.time()
            complete = survival.update(conn, now, deadline, time.monotonic)
            efficiency.rebuild(conn, now)
            ab.rebuild(conn)
            context_files.refresh(conn)
            context_files.price_mix(conn, now)
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('refreshed_at', ?)", (str(now),))
            conn.commit()
    finally:
        conn.close()
    return Outcome(parsed, len(mains), complete)


def main(argv: list[str] | None = None) -> int:
    """CLI: 0 when the store is current, :data:`EXIT_PENDING` when not."""
    parser = argparse.ArgumentParser(prog="todoimpl.tokens.ingest")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--db", type=Path, default=None)
    parser.add_argument("--report-dir", type=Path, default=history.REPORT_DIR)
    parser.add_argument(
        "--budget",
        type=float,
        default=DEFAULT_BUDGET,
        help=f"seconds to read for, {MAX_BUDGET:.0f} at most: run it again while it exits {EXIT_PENDING}",
    )
    args = parser.parse_args(argv)
    started = time.monotonic()
    outcome = run(args.root, args.db, args.report_dir, min(args.budget, MAX_BUDGET))
    sys.stderr.write(
        f"todoimpl.tokens: parsed {outcome.parsed} files, refreshed "
        f"{outcome.finalized} sessions in {time.monotonic() - started:.1f}s"
        f"{'' if outcome.complete else ' (more pending: run again)'}\n"
    )
    return 0 if outcome.complete else EXIT_PENDING


if __name__ == "__main__":
    raise SystemExit(main())
