"""Which test files a change reaches: the record of what each ran, held against the diff (fast_affected.py)."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path, PurePosixPath

from fast_names import Graph, imports, is_test, mentions
from fast_scan import MODULE, blobs_of, scans_of
from fast_trees import common, history, nearest, remember, write

DEPS = "fast-deps"  # under the common git dir: <tree>.json, what each test file ran on that green tree
KEEP_DEPS = 6  # records kept
# A change to one of these can change how every test runs, so it reruns the whole suite.
FULL = frozenset(
    {
        "pyproject.toml",
        "uv.lock",
        ".python-version",
        "Makefile",
        "scripts/fast_affected.py",
        "scripts/fast_names.py",
        "scripts/fast_scan.py",
        "scripts/fast_select.py",
        "scripts/fast_trees.py",
        "scripts/deps_record.py",
        "scripts/fast_stamp.py",
        "scripts/test_shard.py",
        "tests/conftest.py",
    }
)


# --- the record ----------------------------------------------------------------------------------------------------


def _deps_dir(repo: Path) -> Path:
    return common(repo) / DEPS


def load(repo: Path, tree: str) -> dict[str, set[str]] | None:
    """Return {test file: units} recorded for green `tree`, or None."""
    try:
        data = json.loads((_deps_dir(repo) / f"{tree}.json").read_text())
    except OSError, ValueError:
        return None
    names = data["units"]
    return {test: {names[i] for i in ids} for test, ids in data["tests"].items()}


def store(repo: Path, tree: str, record: dict[str, set[str]]) -> None:
    """Keep the record of green `tree` (the newest KEEP_DEPS records stay) and mark `tree` tested."""
    folder = _deps_dir(repo)
    folder.mkdir(exist_ok=True)
    names = sorted({u for units in record.values() for u in units})
    index = {u: i for i, u in enumerate(names)}
    tests = {test: sorted(index[u] for u in units) for test, units in sorted(record.items())}
    write(folder / f"{tree}.json", json.dumps({"units": names, "tests": tests}, separators=(",", ":")))
    old = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[KEEP_DEPS:]
    for path in old:
        path.unlink(missing_ok=True)
    remember(repo, "deps", tree)


def baseline(repo: Path, tree: str) -> tuple[str, list[str]] | None:
    """Return the recorded green tree nearest `tree` and the paths that differ."""
    folder = _deps_dir(repo)
    have = {p.stem for p in folder.glob("*.json")} if folder.is_dir() else set()
    return nearest(repo, [t for t in history(repo, "deps") if t in have], tree)


# --- selection -----------------------------------------------------------------------------------------------------


def _changed_units(old: dict | None, new: dict | None) -> tuple[set[str], bool]:
    """Return the functions that differ between two scans of one file, and whether module-level code differs."""
    if old is None or new is None or "units" not in old or "units" not in new:
        return set(), True
    a, b = old["units"], new["units"]
    return {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}, old["module"] != new["module"]


def select(repo: Path, tree: str) -> tuple[list[str], dict[str, set[str]]] | str:
    """Return the test files of `tree` to run and the baseline record, or why the whole suite must run."""
    found = baseline(repo, tree)
    if found is None:
        return "no recorded green tree yet"
    base, diff = found
    if hit := sorted(set(diff) & FULL):
        return f"{', '.join(hit)} changed"
    record = load(repo, base)
    if record is None:
        return "the record of the green tree is gone"
    blobs = blobs_of(repo, tree)
    scans = scans_of(repo, blobs)
    changed = set(diff)
    old_blobs = {p: s for p, s in blobs_of(repo, base).items() if p in changed}
    old_scans = scans_of(repo, old_blobs) if old_blobs else {}
    graph = Graph(set(blobs) | set(old_blobs))
    hot_units: set[str] = set()  # path::unit that changed
    hot_funcs: set[str] = set()  # files any of whose functions a test ran counts
    hot_any: set[str] = set()  # files any of whose code a test ran counts
    module_changed: set[str] = set()
    semantic: set[str] = set()  # changed in what runs: not Python, or Python whose code differs
    for path in changed:
        if path.endswith(".py") and path in blobs and path in old_blobs:
            units, module = _changed_units(old_scans.get(path), scans.get(path))
            hot_units |= {f"{path}::{u}" for u in units}
            if module:
                module_changed.add(path)
            if units or module:
                semantic.add(path)
        else:  # added, deleted or not Python (a script run by path): any code of it a test ran
            hot_any.add(path)
            semantic.add(path)
            if path.endswith(".py"):
                module_changed.add(path)
    spread = {p for p in semantic if not is_test(p)}  # a changed test file reruns itself, not all naming it
    importers: dict[str, set[str]] = defaultdict(set)
    named: dict[str, set[str]] = defaultdict(set)  # changed file -> files naming it
    for path, scan in scans.items():
        for dep in imports(graph, path, scan) & module_changed:
            importers[dep].add(path)
        for dep in mentions(graph, scan) & spread:
            named[dep].add(path)
    for path in module_changed:
        hot_funcs.add(path)
        hot_funcs |= importers.get(path, set())
    for path in spread:
        hot_any |= named.get(path, set())
    helpers = _helpers(graph, scans)
    picked = []
    for test in sorted(p for p in blobs if is_test(p)):
        units = record.get(test)
        own = helpers(test)
        if (
            units is None
            or own & changed
            or any(imports(graph, h, scans[h]) & module_changed for h in own if h in scans)
            or any(mentions(graph, scans[h]) & semantic for h in own if h in scans)
            or _ran_hot(units, hot_units, hot_funcs, hot_any)
        ):
            picked.append(test)
    return picked, record


def _ran_hot(units: set[str], hot_units: set[str], hot_funcs: set[str], hot_any: set[str]) -> bool:
    """Tell whether a test file ran a changed unit, a function of a `hot_funcs` file or code of a `hot_any` one."""
    if units & hot_units:
        return True
    for u in units:
        path, _, name = u.partition("::")
        if path in hot_any or (path in hot_funcs and name != MODULE):
            return True
    return False


def _helpers(graph: Graph, scans: dict[str, dict]) -> object:
    """Return a function: test file -> it, its conftest files and the tests/ modules they import, transitively."""
    memo: dict[str, frozenset[str]] = {}

    def direct(path: str) -> set[str]:
        out = {p for p in imports(graph, path, scans.get(path, {})) if p.startswith("tests/") and p in scans}
        for parent in PurePosixPath(path).parents:
            conf = f"{parent}/conftest.py" if str(parent) != "." else "conftest.py"
            if conf in scans and conf != path:
                out.add(conf)
        return out

    def closure(test: str) -> frozenset[str]:
        if test not in memo:
            seen = {test}
            todo = [test]
            while todo:
                for dep in direct(todo.pop()):
                    if dep not in seen:
                        seen.add(dep)
                        todo.append(dep)
            memo[test] = frozenset(seen)
        return memo[test]

    return closure
