"""Read-only tally of the stall log: what each cause cost before and after each shipped guard, and the stream
gap behind each episode (the measuring round of the stall and heavy-build parts, 2026-12-04).

`scripts/stall_report.py` prints it. Nothing here writes. A guard is a commit that stops a class of stall at
its source; the table tells which signatures it already closed (no episode after its time) and which still
come back.
"""

from __future__ import annotations

import functools
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

# (name, when it shipped, the signature prefix it closes)
GUARDS: tuple[tuple[str, float, str], ...] = (
    ("bash-cap-40s", datetime(2026, 11, 21, 12, 0, tzinfo=UTC).timestamp(), "stall-job-"),
    ("stall-clock-fixes", datetime(2026, 11, 27, 12, 4, tzinfo=UTC).timestamp(), "stall-model"),
    ("wait-shims", datetime(2026, 11, 27, 14, 12, tzinfo=UTC).timestamp(), "stall-job-"),
    ("no-background", datetime(2026, 12, 4, 10, 56, tzinfo=UTC).timestamp(), "stall-job-"),
)


@dataclass(frozen=True)
class Episode:
    """One filed stall: its card, signature, quiet seconds and start."""

    card: str
    signature: str
    idle: int
    since: float
    at: float


def episodes(log: Path) -> list[Episode]:
    """Return every filed episode of a `stalls.jsonl` (the end lines carry no signature and are skipped)."""
    out: list[Episode] = []
    try:
        lines = log.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and "signature" in row and isinstance(row.get("at"), int | float):
            out.append(Episode(str(row.get("card")), str(row["signature"]), int(row.get("idle", 0)),
                               float(row.get("since", row["at"])), float(row["at"])))  # fmt: skip
    return out


def after(rows: Iterable[Episode], at: float) -> int:
    """Return how many episodes began at or after `at`."""
    return sum(1 for r in rows if r.since >= at)


def table(rows: list[Episode]) -> list[tuple[str, int, dict[str, int]]]:
    """Return per signature: its count and, per guard that applies to it, the episodes after the guard."""
    groups: dict[str, list[Episode]] = defaultdict(list)
    for row in rows:
        groups[row.signature].append(row)
    return [
        (sig, len(groups[sig]), {n: after(groups[sig], at) for n, at, pre in GUARDS if sig.startswith(pre)})
        for sig in sorted(groups, key=lambda s: (-len(groups[s]), s))
    ]


STAMP = re.compile(rb'"timestamp":\s*"([^"]+)"')
HEADS = (b'{"type":"assistant"', b'{"type":"user"', b'{"type": "assistant"', b'{"type": "user"')


@functools.lru_cache(maxsize=256)
def gaps(stream: Path) -> tuple[tuple[float, float], ...]:
    """Return (start, seconds) of every gap between two real stream lines (a message or a tool result).

    A stream is 100 MB at worst and its lines are huge, so a line is picked by its first bytes and its time cut
    out with a regex instead of parsing the JSON; the result is kept per file.
    """
    times: list[float] = []
    try:
        with stream.open("rb") as fh:
            for line in fh:
                if line.startswith(HEADS) and (found := STAMP.search(line)):
                    try:
                        times.append(datetime.fromisoformat(found[1].decode()).timestamp())
                    except ValueError:
                        continue
    except OSError:
        return ()
    times.sort()
    return tuple((a, b - a) for a, b in zip(times, times[1:], strict=False))


def stream_gap(run_dir: Path, ep: Episode) -> float | None:
    """Return the stream gap that holds the episode's start, None when no stream of the card covers it."""
    best: float | None = None
    for stream in sorted(run_dir.glob("*.stream.jsonl")):
        for start, seconds in gaps(stream):
            if start - 1 <= ep.since <= start + seconds + 1 and (best is None or seconds > best):
                best = seconds
    return best


def longest(run_dir: Path, since: float = 0.0) -> float:
    """Return the longest stream gap of a card's turns that began at or after `since` (0 when none)."""
    return max((s for st in run_dir.glob("*.stream.jsonl") for a, s in gaps(st) if a >= since), default=0.0)


def render(rows: list[Episode], root: Path | None = None) -> str:
    """Return the report text: the before/after table, then each `stall-model` episode with its stream gap."""
    lines = [f"{len(rows)} episodes, {len({r.card for r in rows})} cards", ""]
    lines.append(f"{'signature':42} {'count':>5}  episodes after each guard")
    for sig, count, per in table(rows):
        lines.append(f"{sig:42} {count:>5}  " + ("  ".join(f"{k}={v}" for k, v in per.items()) or "-"))
    lines += ["", "stall-model episodes (stream gap = the quiet the model alone caused):"]
    for ep in sorted((r for r in rows if r.signature == "stall-model"), key=lambda r: r.since):
        gap = stream_gap(root / ep.card, ep) if root is not None else None
        when = datetime.fromtimestamp(ep.since, UTC).strftime("%m-%d %H:%M:%S")
        lines.append(
            f"  {when} {ep.card:12} idle {ep.idle:>3} s  gap {'n/a' if gap is None else f'{gap:.0f} s'}"
        )
    return "\n".join(lines) + "\n"
