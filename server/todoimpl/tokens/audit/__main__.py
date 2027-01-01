"""Command-line entry point for the token audit.

Fails closed. If the per-axis rollup does not reconcile with the raw usage
figures the API reported, the run exits non-zero instead of printing a report
that quietly lost or double-counted sessions — a plausible-looking wrong number
is worse than no number, because it gets acted on.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from itertools import repeat
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.tokens import prices
from todoimpl.tokens.audit import (
    attribute,
    breakdown,
    discover,
    filecache,
    history,
    notes,
    report,
    review,
    session_cache,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from todoimpl.tokens.audit.model import Session

TRANSCRIPT_ROOT = Path.home() / ".claude" / "projects"
DEFAULT_DAYS = 7
SECONDS_PER_DAY = 86400
# Largest acceptable relative gap between the axis rollup and the raw usage
# totals. The two are computed independently, so anything above rounding noise
# means a session was mis-attributed.
MAX_DRIFT = 0.01
EXIT_DRIFT = 2
# From this many transcripts on, a pool parses them; fewer are not worth its start.
POOL_MIN_FILES = 500
POOL_WORKERS = 6
POOL_CHUNK = 16
EXIT_NO_DATA = 3


def _build_parser() -> argparse.ArgumentParser:
    """Define the CLI surface."""
    parser = argparse.ArgumentParser(
        prog="python -m todoimpl.tokens.audit",
        description="Rank Claude Code token spend from local transcripts.",
    )
    parser.add_argument(
        "--days",
        type=float,
        default=DEFAULT_DAYS,
        help=f"rolling window size in days (default {DEFAULT_DAYS})",
    )
    parser.add_argument(
        "--since",
        type=float,
        default=None,
        help="window start as a unix timestamp (overrides --days)",
    )
    parser.add_argument(
        "--until",
        type=float,
        default=None,
        help="window end as a unix timestamp (default: now)",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=TRANSCRIPT_ROOT,
        help="transcript directory to scan",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=report.REPORT_DIR,
        help="directory to write the report into",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the machine-readable snapshot instead of the table",
    )
    parser.add_argument(
        "--recommend",
        action="store_true",
        help="append rule-based candidate levers to the report",
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="analyse without writing report files",
    )
    return parser


def _load_all(paths: list[Path], window: tuple[float, float]) -> Iterator[Session]:
    """Every path's session, in order; a large window is parsed by a few processes.

    A cold window is gigabytes of transcripts: one process needs over a minute
    for it, which is past the 60 s cap on one action (token round 2027-01-01).
    """
    if len(paths) < POOL_MIN_FILES:
        yield from (session_cache.load(path, window) for path in paths)
        return
    with ProcessPoolExecutor(max_workers=POOL_WORKERS) as pool:
        yield from pool.map(session_cache.load, paths, repeat(window), chunksize=POOL_CHUNK)


def _collect(root: Path, since: float, until: float) -> list[Session]:
    """Load and annotate every transcript inside the window."""
    paths = list(discover.find_transcripts(root, since))
    sessions = [session for session in _load_all(paths, (since, until)) if session.turns]
    filecache.prune()
    return sessions


def main(argv: list[str] | None = None) -> int:
    """Run the audit and return a process exit code."""
    args = _build_parser().parse_args(argv)
    started = time.monotonic()
    until = args.until if args.until is not None else time.time()
    # Default start: where the previous analysis ended, so repeated runs tile
    # time without gaps or overlap. --days applies only on the very first run.
    last_end = history.default_since(args.out)
    if args.since is not None:
        since = args.since
    elif last_end is not None:
        since = last_end
    else:
        since = until - args.days * SECONDS_PER_DAY

    sessions = _collect(args.root, since, until)
    if not sessions:
        sys.stderr.write(f"No transcripts with usage data under {args.root}\n")
        return EXIT_NO_DATA

    totals, axes = attribute.build(sessions)
    drift = attribute.reconcile(totals, sessions)
    window = report.Window(since=since, until=until)
    snap = report.snapshot(totals, axes, window, len(sessions))
    book = prices.load()
    priced = breakdown.build(sessions, book)
    snap["v"] = review.SNAPSHOT_VERSION
    snap["effective_window"] = {"since": priced.earliest, "until": priced.latest}
    snap["metrics"] = breakdown.metrics(priced) | review.extra_metrics(totals, axes, priced.days)
    noted = notes.section(args.root, book, sessions, (since, until))
    if noted is not None:
        snap["metrics"] |= noted[0]
    previous = history.last_snapshot(args.out)
    found = review.candidates(snap, previous) if args.recommend else None
    if found is not None:
        # Persisted so the dashboard reads proposed levers as data instead of
        # re-parsing this run's markdown table.
        snap["levers"] = [asdict(lever) for lever in found]
    markdown = report.render(totals, axes, window, sessions, snap, None)
    markdown += "\n".join(
        [
            "",
            *breakdown.render(priced),
            "",
            *review.render(snap, previous, levers=args.recommend, found=found),
            *(noted[1] if noted is not None else []),
            "",
        ],
    )

    if not args.no_write:
        written = report.write(markdown, snap, args.out)
        history.save_snapshot(snap, args.out)
        if noted is not None:
            notes.write_json(noted[2], args.out)
        sys.stderr.write(f"Wrote {written}\n")

    sys.stdout.write(json.dumps(snap, indent=2) if args.json else markdown)
    elapsed = time.monotonic() - started
    sys.stderr.write(f"Analysed {len(sessions)} sessions in {elapsed:.2f}s\n")

    if drift > MAX_DRIFT:
        sys.stderr.write(
            f"RECONCILIATION FAILED: axis rollup differs from raw usage by "
            f"{drift * 100:.2f}% (limit {MAX_DRIFT * 100:.0f}%)\n",
        )
        return EXIT_DRIFT
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
