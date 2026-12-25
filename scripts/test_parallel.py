"""Run a many-file pytest call on xdist workers when the caller did not choose (T2644).

`uv run pytest tests/runner tests/stall` ran ~200 files in ONE process (258 s, a build slot held over 60 s).
Most tests wait on processes and sockets, so a bare run of many files now gets `TEST_JOBS` workers, like
`make test-shard` (which names `-n` itself and is left alone). A small run (a file, a test id) stays
in-process: the workers' start-up would cost more than it saves.

A run that stops at a failure (`-x`, `--maxfail`) hands its tests out one by one (d378f404). A worker always
finishes what it was given, and work stealing gives everything out at the start: after the first failure one
worker ran its whole share of build queue tests alone, and the failed run took 130 s, a green one 41 s.
"""

from __future__ import annotations

import os
from argparse import Namespace
from pathlib import Path

WORKERS = 12  # most tests wait, they do not compute: 26 s, with the Makefile's 6 a shard 41 s (d378f404)
MIN_FILES = 12  # fewer test files than this run in-process
OFF_VAR = "TODOIMPL_SERIAL"  # set to 1: never switch xdist on


def count_files(root: Path, args: list[str]) -> int:
    """Return how many `test_*.py` files the path arguments (not `::` ids) name, counted up to MIN_FILES."""
    total = 0
    for arg in args:
        if "::" in arg or arg.startswith("-"):
            return 0  # a single test id or an option value: a focused run
        path = Path(arg) if Path(arg).is_absolute() else root / arg
        if path.is_file():
            total += path.name.startswith("test_")
        elif path.is_dir():
            for _ in path.rglob("test_*.py"):
                total += 1
                if total >= MIN_FILES:
                    return total
    return total


def wanted(option: Namespace, args: list[str], root: Path) -> bool:
    """Return whether this bare run should get xdist workers (`option` is `config.option`)."""
    if os.environ.get(OFF_VAR) == "1" or os.environ.get("PYTEST_XDIST_WORKER"):
        return False
    named = getattr(option, "numprocesses", None) is not None or getattr(option, "dist", "no") != "no"
    if not hasattr(option, "numprocesses") or named:
        return False  # xdist is off (-p no:xdist) or the caller named -n / --dist
    if any(getattr(option, name, False) for name in ("usepdb", "collectonly", "trace")):
        return False
    if getattr(option, "capture", "fd") == "no":
        return False  # -s: the caller wants live output, workers hide it
    return count_files(root, args or ["tests"]) >= MIN_FILES


def apply(option: Namespace, args: list[str], root: Path) -> bool:
    """Switch `option` to WORKERS xdist workers when `wanted`; return whether it did."""
    if not wanted(option, args, root):
        return False
    option.numprocesses = WORKERS
    if getattr(option, "maxfail", 0):
        option.dist, option.maxschedchunk = "load", 1
    else:
        option.dist = "worksteal"
    return True
