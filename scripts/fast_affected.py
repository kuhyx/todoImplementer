#!/usr/bin/env python3
"""Rerun only the gate steps and test files a change can reach, so `make fast` takes seconds (2026-11-28).

The whole suite is ~22k tests, ~100 s of wall time inside the 20 % CPU cap, mostly integration tests that wait on
processes. A test whose inputs did not change since a tree it passed on passes again (the tests are hermetic).
So `make fast` diffs the working tree against the nearest tree the step last passed on (`history`, shared by
every worktree of the repo):

- `skip <step> <tree>` exits 0 when no file the step reads changed (web-build and web-test read `app/`, md reads
  the `*.md` names).
- `run <tree> -- <cap prefix>` runs the test files a change reaches (none: done at once) and records what they
  ran; exit 3 asks for the whole suite (`make test`): a dependency pin, the Makefile or the gate scripts
  changed, or no recorded green tree is at hand.

What a test file reaches comes from a record (scripts/deps_record.py): every function and method each test file
ran, in its process and in every Python subprocess it started, written by `make test` and by each `run`. A test
file reruns when, between the baseline and the working tree:

1. it is new, or it or a tests/ helper it imports (its conftest files too) changed;
2. a function or method it ran changed (by AST, docstrings aside), or its file is gone;
3. module-level code (imports, constants, class bodies, signatures, decorators) of a file changed, and it ran a
   function of that file or of a file importing it, or a tests/ helper of it imports the file;
4. a non-Python file changed that it (or a tests/ helper) names, or that a file it ran code of names: a path, a path suffix, a basename, a directory path (one with a slash: a bare word such as `scripts` is a
   name, not a path, T2656), a glob pattern in a string literal; `make` names the Makefile.

Not seen: a test that runs a repo file copied out of the tree (its helper names the file, so rule 4 holds), and
module-level values passed on through two or more imports. `make test` (the board's Checks stage, before every
Ship) still runs the whole suite and refreshes the record.

A Python change that leaves the code as it was (comments, docstrings) reruns only the test files whose own
files or tests/ helpers changed, and a changed test file does not spread to the files that only name it
(test_shard.py globs every test file).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import deps_record
from fast_names import is_test
from fast_scan import blobs_of
from fast_select import select, store
from fast_trees import common, remember, skip, write

NEED_FULL = 3  # `run` exit code: run the whole suite instead
CHUNK_BYTES = 0.07  # one pytest run takes at most this share of the suite's test bytes (each under 60 s)


# --- running the pick ----------------------------------------------------------------------------------------------


def _chunks(repo: Path, files: list[str]) -> list[list[str]]:
    """Split the pick into runs of at most CHUNK_BYTES of the suite's test bytes, each under the 60 s cap."""
    sizes = {f: (repo / f).stat().st_size for f in files}
    total = sum(p.stat().st_size for p in repo.glob("tests/**/test_*.py")) or 1
    limit = CHUNK_BYTES * total
    chunks: list[list[str]] = [[]]
    used = 0
    for f in sorted(files, key=lambda f: -sizes[f]):
        if chunks[-1] and used + sizes[f] > limit:
            chunks.append([])
            used = 0
        chunks[-1].append(f)
        used += sizes[f]
    return [c for c in chunks if c]


def _run_chunk(repo: Path, chunk: list[str], prefix: list[str]) -> dict[str, set[str]] | None:
    """Run one chunk of test files in its own capped pytest; return what each ran, None when it failed."""
    work = Path(tempfile.mkdtemp(prefix="todoimpl-fast."))
    try:
        listing = work / "only.txt"
        listing.write_text("\n".join(chunk) + "\n")
        jobs = (
            ["-n", str(min(6, len(chunk))), "--dist", "worksteal"] if len(chunk) > 2 else ["-p", "no:xdist"]
        )
        env = {k: v for k, v in os.environ.items() if not k.startswith("TODOIMPL_TEST_") and k != "FAST_KEY"}
        env |= {"TODOIMPL_TEST_ONLY": str(listing), deps_record.DIR_VAR: str(work / "deps")}
        argv = [*prefix, "pytest", *jobs, f"--basetemp={work / 'tmp'}", "-q", "-p", "no:cacheprovider"]
        rc = subprocess.run(argv, env=env, cwd=repo, check=False).returncode  # noqa: S603 - the Makefile's own
        return deps_record.merge(work / "deps") if rc == 0 else None
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run(repo: Path, tree: str, prefix: list[str]) -> int:
    """Run the pick under `prefix` (the capped pytest launcher); store the new record when it passes."""
    picked = select(repo, tree)
    if isinstance(picked, str):
        print(f"make fast: whole suite ({picked})")
        return NEED_FULL
    files, record = picked
    if not files:
        print("make fast: no test reaches the change")
        _keep(repo, tree, record, {}, [])
        return 0
    print(
        f"make fast: {len(files)} of {sum(1 for t in blobs_of(repo, tree) if is_test(t))} test files reach the change"
    )
    fresh: dict[str, set[str]] = {}
    for chunk in _chunks(repo, files):
        got = _run_chunk(repo, chunk, prefix)
        if got is None:
            return 1
        fresh |= got
    _keep(repo, tree, record, fresh, files)
    return 0


# --- the same pick as separate calls (T2659) -----------------------------------------------------------------------
# `make fast-chunks` prints how many chunks the pick has, `make fast-chunk N=k` runs chunk k alone (one slot hold, under
# 60 s), `make fast-finish` stores the record and marks the tests green once every chunk ran. Each call is one step.


def _state(repo: Path, tree: str) -> Path:
    return common(repo) / "fast-chunks" / tree


def chunk_count(repo: Path, tree: str) -> int:
    """Print the number of chunks of the pick (0: nothing to run); NEED_FULL names the whole-suite shards instead."""
    picked = select(repo, tree)
    if isinstance(picked, str):
        print(f"whole suite ({picked}): `make test-shard SHARD=k` for k in 1..SHARDS, then `make test-cov`")
        return NEED_FULL
    print(len(_chunks(repo, picked[0])) if picked[0] else 0)
    return 0


def run_chunk(repo: Path, tree: str, number: int, prefix: list[str]) -> int:
    """Run chunk `number` (1-based) of the pick and keep what it ran for `finish`."""
    picked = select(repo, tree)
    if isinstance(picked, str):
        print(f"make fast-chunk: whole suite ({picked}): use `make test-shard`")
        return NEED_FULL
    chunks = _chunks(repo, picked[0])
    if not 1 <= number <= len(chunks):
        print(f"make fast-chunk: no chunk {number} (the pick has {len(chunks)})", file=sys.stderr)
        return 2
    got = _run_chunk(repo, chunks[number - 1], prefix)
    if got is None:
        return 1
    folder = _state(repo, tree)
    folder.mkdir(parents=True, exist_ok=True)
    write(folder / f"{number}.json", json.dumps({t: sorted(u) for t, u in got.items()}))
    print(f"make fast-chunk: {number} of {len(chunks)} green ({len(chunks[number - 1])} test files)")
    return 0


def finish(repo: Path, tree: str) -> int:
    """Store the record of the pick once every chunk of it ran green (exit 1 names the chunks still missing)."""
    picked = select(repo, tree)
    if isinstance(picked, str):
        print(f"make fast-finish: whole suite ({picked}): use `make test-shard`, then `make test-cov`")
        return NEED_FULL
    files, record = picked
    folder = _state(repo, tree)
    count = len(_chunks(repo, files)) if files else 0
    missing = [n for n in range(1, count + 1) if not (folder / f"{n}.json").is_file()]
    if missing:
        print(f"make fast-finish: chunks not run green yet: {', '.join(map(str, missing))}", file=sys.stderr)
        return 1
    fresh: dict[str, set[str]] = {}
    for n in range(1, count + 1):
        for test, units in json.loads((folder / f"{n}.json").read_text()).items():
            fresh.setdefault(test, set()).update(units)
    _keep(repo, tree, record, fresh, files)
    shutil.rmtree(folder, ignore_errors=True)
    print(f"make fast-finish: {count} chunks green, record stored")
    return 0


# --- an ad-hoc run of some test directories as separate calls (T2659) -----------------------------------------------


def dir_chunks(repo: Path, dirs: list[str]) -> list[list[str]]:
    """Return the test files under `dirs` split into chunks each under 60 s (the same size rule as the pick)."""
    files = sorted({str(p.relative_to(repo)) for d in dirs for p in (repo / d).glob("**/test_*.py")})
    return _chunks(repo, files)


def run_dir_chunk(repo: Path, number: int, dirs: list[str], prefix: list[str]) -> int:
    """Run chunk `number` (1-based) of the test files under `dirs` alone."""
    chunks = dir_chunks(repo, dirs)
    if not 1 <= number <= len(chunks):
        print(f"make test-dir-chunk: no chunk {number} (there are {len(chunks)})", file=sys.stderr)
        return 2
    code = 0 if _run_chunk(repo, chunks[number - 1], prefix) is not None else 1
    if code == 0:
        print(f"make test-dir-chunk: {number} of {len(chunks)} green ({len(chunks[number - 1])} test files)")
    return code


def _keep(
    repo: Path, tree: str, record: dict[str, set[str]], fresh: dict[str, set[str]], rerun: list[str]
) -> None:
    """Store `tree`'s record: the baseline's for the tests not rerun, the fresh one for the rest."""
    tests = {t for t in blobs_of(repo, tree) if is_test(t)}
    merged = {t: u for t, u in record.items() if t in tests and t not in rerun}
    merged |= {t: fresh.get(t, set()) for t in rerun}
    store(repo, tree, merged)


def store_run(repo: Path, tree: str, run_dir: Path) -> None:
    """Store the record a whole-suite run left in `run_dir` (`make test`, `make test-cov`)."""
    if run_dir.is_dir():
        store(repo, tree, deps_record.merge(run_dir))


def _per_call(repo: Path, argv: list[str]) -> int | None:
    """Run a per-call step (`chunks`, `chunk`, `finish`, `dirs`); None when `argv` is none of them."""
    match argv:
        case ["chunks", tree]:
            return chunk_count(repo, tree)
        case ["chunk", tree, number, "--", *prefix] if number.isdigit():
            return run_chunk(repo, tree, int(number), prefix)
        case ["finish", tree]:
            return finish(repo, tree)
        case ["dirs", "count", *dirs] if dirs:
            print(len(dir_chunks(repo, dirs)))
            return 0
        case ["dirs", number, *rest] if number.isdigit() and "--" in rest:
            cut = rest.index("--")
            return run_dir_chunk(repo, int(number), rest[:cut], rest[cut + 1 :])
    return None


def main(argv: list[str]) -> int:
    """Run one command: `remember`, `skip`, `run`, `store`, `select`, or a per-call step (see `_per_call`)."""
    repo = Path()
    match argv:
        case ["remember", step, tree]:
            remember(repo, step, tree)
            return 0
        case ["skip", step, tree]:
            return 0 if skip(repo, step, tree) else 1
        case ["run", tree, "--", *prefix]:
            return run(repo, tree, prefix)
        case ["store", tree, run_dir]:
            store_run(repo, tree, Path(run_dir))
            return 0
        case ["select", tree]:
            picked = select(repo, tree)
            print(f"FULL: {picked}" if isinstance(picked, str) else "\n".join(picked[0]))
            return 0
        case _ if (code := _per_call(repo, argv)) is not None:
            return code
        case _:
            usage = (
                "remember|skip <step> <tree> | run <tree> -- <prefix> | store <tree> <dir> | select <tree>"
                " | chunks|finish <tree> | chunk <tree> <n> -- <prefix>"
                " | dirs count <dir>... | dirs <n> <dir>... -- <prefix>"
            )
            print(f"usage: fast_affected.py {usage}", file=sys.stderr)
            return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
