#!/usr/bin/env python3
"""Print the test files of shard K of N, so `make test` runs as N calls each under 60 s (T2416).

Usage: test_shard.py K N (1 <= K <= N). Files are dealt heaviest first to the lightest shard; each file lands
in exactly one shard, so the N shards together run the whole suite once. A file's weight is the seconds a past
shard run recorded for it (`record`, ~/.cache/todoImplementer/test-durations.json, T2645); a file not recorded
yet (a new one) weighs its size times the suite's seconds-per-byte, and with no record at all the size alone
stands in for run time. File size alone was a poor proxy: shards ran 11 to 19 s apart.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
from pathlib import Path

SHARD_VAR = "TODOIMPL_TEST_SHARD"  # k/N: the root conftest keeps shard k of N
DURATIONS_VAR = "TODOIMPL_TEST_DURATIONS"  # path of the recorded seconds per test file


def durations_path() -> Path:
    """Return the file the recorded seconds per test file live in."""
    if given := os.environ.get(DURATIONS_VAR):
        return Path(given)
    return Path.home() / ".cache" / "todoImplementer" / "test-durations.json"


def load_durations(path: Path | None = None) -> dict[str, float]:
    """Return {repo-relative test file: seconds}, empty when nothing is recorded or the file is unreadable."""
    try:
        raw = json.loads((path or durations_path()).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    if not isinstance(raw, dict):
        return {}
    return {
        k: float(v) for k, v in raw.items() if isinstance(k, str) and isinstance(v, int | float) and v >= 0
    }


def record(seconds: dict[str, float], path: Path | None = None) -> None:
    """Merge `seconds` (file -> seconds of this run) into the record; a failed write is ignored."""
    target = path or durations_path()
    merged = load_durations(target) | {k: round(v, 3) for k, v in seconds.items()}
    tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(merged, sort_keys=True), encoding="utf-8")
        tmp.replace(target)
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)


def weights(root: Path, found: list[Path], durations: dict[str, float]) -> dict[Path, float]:
    """Return each file's weight: its recorded seconds, else its size at the recorded seconds-per-byte."""
    known = [
        (durations[str(p.relative_to(root))], p.stat().st_size)
        for p in found
        if str(p.relative_to(root)) in durations
    ]
    total_bytes = sum(size for _, size in known)
    rate = sum(sec for sec, _ in known) / total_bytes if total_bytes else 1.0
    return {p: durations.get(str(p.relative_to(root)), p.stat().st_size * rate) for p in found}


def files(root: Path, shard: int, shards: int, durations: dict[str, float] | None = None) -> list[str]:
    """Return the sorted repo-relative test files of `shard` (1-based) out of `shards`.

    `durations` defaults to the recorded ones; pass `{}` to split by size alone.
    """
    found = sorted(root.glob("tests/**/test_*.py"))
    weight = weights(root, found, load_durations() if durations is None else durations)
    found.sort(key=lambda p: (-weight[p], str(p)))
    loads = [0.0] * shards
    picked: list[list[str]] = [[] for _ in range(shards)]
    for path in found:
        lightest = loads.index(min(loads))
        loads[lightest] += weight[path]
        picked[lightest].append(str(path.relative_to(root)))
    return sorted(picked[shard - 1])


def main(argv: list[str]) -> int:
    """Print shard K of N, one file per line; 2 on bad arguments."""
    try:
        shard, shards = (int(a) for a in argv)
    except ValueError:
        print("usage: test_shard.py K N", file=sys.stderr)
        return 2
    if not 1 <= shard <= shards:
        print("usage: test_shard.py K N", file=sys.stderr)
        return 2
    print("\n".join(files(Path(), shard, shards)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
