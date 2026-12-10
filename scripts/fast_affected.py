#!/usr/bin/env python3
"""Rerun only the gate steps and test files a change can reach, so `make fast` takes seconds (2026-11-28).

The whole suite is ~22k tests, ~100 s of wall time inside the 20 % CPU cap, mostly integration tests that wait on
processes. A test whose inputs did not change since a tree it passed on passes again (the tests are hermetic).
So `make fast` diffs the working tree against the nearest tree the step last passed on (`history`, shared by
every worktree of the repo):

- `skip <step> <tree>` exits 0 when no file the step reads changed (web-build and web-test read `web/`, md reads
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

import ast
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path, PurePosixPath

import deps_record

HISTORY = "fast-history"  # under the common git dir: one file per step, the trees it passed on, newest last
DEPS = "fast-deps"  # under the common git dir: <tree>.json, what each test file ran on that green tree
CACHE = "fast-affected-cache.json"  # per blob: its imports, the names its text points at, its unit hashes
KEEP = 200  # trees remembered per step
KEEP_DEPS = 6  # records kept
CANDIDATES = 30  # newest green trees tried as the baseline
NEED_FULL = 3  # `run` exit code: run the whole suite instead
# A change to one of these can change how every test runs, so it reruns the whole suite.
FULL = frozenset(
    {
        "pyproject.toml",
        "uv.lock",
        ".python-version",
        "Makefile",
        "scripts/fast_affected.py",
        "scripts/deps_record.py",
        "scripts/fast_stamp.py",
        "scripts/test_shard.py",
        "tests/conftest.py",
    }
)
ROOTS = ("server", "scripts", "tests/shims", "deploy", "")  # pytest's pythonpath plus the rootdir
STEP_INPUTS = {  # the gate steps a diff can skip: the files each reads
    "web-build": ("web/*", "contracts/*", "Makefile"),
    "web-test": ("web/*", "contracts/*", "tests/fixtures/*", "Makefile"),
    "md": ("*.md", "scripts/check_md_naming.sh", "Makefile"),
}
EXEC_SUFFIXES = (".sh", ".bash", ".yaml", ".yml", ".service", ".timer", ".toml", ".cfg", ".ini")
EXEC_NAMES = frozenset({"Makefile", "package.json"})
TOKEN = re.compile(r"[\w.*?/-]+")
GLOB = "*?"
DOTTED = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+")
ALIASES = {"make": ("Makefile",)}
MODULE = "<module>"
SCAN_VERSION = 2  # bump when a scan's shape changes: old cache entries are rescanned
CHUNK_BYTES = 0.07  # one pytest run takes at most this share of the suite's test bytes (each under 60 s)


def _git(repo: Path, *args: str, data: bytes | None = None) -> bytes:
    """Run git in `repo` and return its raw stdout."""
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["git", "-C", str(repo), *args],  # noqa: S607 - git from PATH, like every gate script
        check=True,
        capture_output=True,
        input=data,
    ).stdout


def _common(repo: Path) -> Path:
    """Return the git dir every worktree of the repo shares."""
    return (repo / _git(repo, "rev-parse", "--git-common-dir").decode().strip()).resolve()


def _write(path: Path, text: str) -> None:
    """Replace `path` atomically (steps of two worktrees may write at once)."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text)
    tmp.replace(path)


# --- green trees ---------------------------------------------------------------------------------------------------


def remember(repo: Path, step: str, tree: str) -> None:
    """Add `tree` to the trees `step` passed on, for every worktree of the repo."""
    folder = _common(repo) / HISTORY
    folder.mkdir(exist_ok=True)
    path = folder / step
    trees = [t for t in (path.read_text().split() if path.is_file() else []) if t != tree]
    _write(path, "\n".join([*trees[-(KEEP - 1) :], tree]) + "\n")


def _history(repo: Path, step: str) -> list[str]:
    """Return the trees `step` passed on, newest first."""
    path = _common(repo) / HISTORY / step
    return list(reversed(path.read_text().split())) if path.is_file() else []


def _diff(repo: Path, old: str, new: str) -> list[str] | None:
    """Return the paths that differ between two trees, or None when `old` is gone from the object store."""
    try:
        out = _git(repo, "diff-tree", "-r", "--no-renames", "--name-only", "-z", old, new)
    except subprocess.CalledProcessError:
        return None
    return [p for p in out.decode().split("\0") if p]


def nearest(repo: Path, trees: list[str], tree: str) -> tuple[str, list[str]] | None:
    """Return the tree of `trees` (newest first) that differs least from `tree`, with the paths that differ."""
    best: tuple[str, list[str]] | None = None
    for old in trees[:CANDIDATES]:
        diff = _diff(repo, old, tree)
        if diff is not None and (best is None or len(diff) < len(best[1])):
            best = (old, diff)
            if not diff:
                break
    return best


def skip(repo: Path, step: str, tree: str) -> bool:
    """Tell whether `step` passed on a tree that differs from `tree` in no file the step reads."""
    pats = STEP_INPUTS.get(step)
    found = nearest(repo, _history(repo, step), tree)
    if found is None or pats is None:
        return False
    return not any(
        fnmatch.fnmatchcase(p, pat) or fnmatch.fnmatchcase(PurePosixPath(p).name, pat)
        for p in found[1]
        for pat in pats
    )


# --- scanning one file ---------------------------------------------------------------------------------------------


def _strip_doc(body: list[ast.stmt]) -> list[ast.stmt]:
    """Return a body without its docstring."""
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        if isinstance(body[0].value.value, str):
            return body[1:]
    return body


def _units(tree: ast.Module) -> tuple[dict[str, str], str]:
    """Return {qualname: AST dump of its body} of every function and method, and the dump of the module-level rest.

    The module-level rest keeps each def's signature and decorators (they run at import) with its body cut.
    """
    units: dict[str, str] = {}

    def walk(body: list[ast.stmt], prefix: str) -> list[ast.stmt]:
        out: list[ast.stmt] = []
        for node in _strip_doc(body):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                name = f"{prefix}{node.name}"
                units[name] = ast.dump(ast.Module(body=_strip_doc(node.body), type_ignores=[]))
                shell = type(node)(**{**node.__dict__, "body": [ast.Pass()]})
                out.append(shell)
            elif isinstance(node, ast.ClassDef):
                shell = ast.ClassDef(**{**node.__dict__, "body": walk(node.body, f"{prefix}{node.name}.")})
                out.append(shell)
            elif isinstance(node, ast.If | ast.Try | ast.With | ast.For | ast.While):
                fields = dict(node.__dict__)
                for key in ("body", "orelse", "finalbody"):
                    if isinstance(fields.get(key), list):
                        fields[key] = walk(fields[key], prefix)
                if isinstance(node, ast.Try):
                    fields["handlers"] = [
                        ast.ExceptHandler(**{**h.__dict__, "body": walk(h.body, prefix)})
                        for h in node.handlers
                    ]
                out.append(type(node)(**fields))
            else:
                out.append(node)
        return out

    rest = walk(tree.body, "")
    return units, ast.dump(ast.Module(body=rest, type_ignores=[]))


def _docstrings(tree: ast.AST) -> set[int]:
    """Return the ids of the docstring nodes: prose, not inputs."""
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                ids.add(id(first.value))
    return ids


def _scan_py(text: str) -> dict:
    """Return a Python file's imports, string literals, unit hashes and module-level hash."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {"broken": True}
    imports: list[list] = []  # [level, module, [names]]
    strings: set[str] = set()
    dynamic = False
    skip_ids = _docstrings(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend([0, a.name, []] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.append([node.level, node.module or "", [a.name for a in node.names]])
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip_ids:
            if len(node.value) < 4000:
                strings.add(node.value)
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name in ("import_module", "__import__") and not (
                node.args and isinstance(node.args[0], ast.Constant)
            ):
                dynamic = True
    units, rest = _units(tree)
    return {
        "imports": imports,
        "strings": sorted(strings),
        "dynamic": dynamic,
        "units": {k: _digest(v) for k, v in units.items()},
        "module": _digest(rest),
    }


def _digest(text: str) -> str:
    """Return a short stable digest (Python's hash() is salted per process)."""
    return hashlib.blake2b(text.encode(), digest_size=8).hexdigest()


def _executable(path: str, head: bytes) -> bool:
    """Tell whether a text file runs things (so the paths it names are its inputs)."""
    name = PurePosixPath(path).name
    return name in EXEC_NAMES or name.endswith(EXEC_SUFFIXES) or head.startswith(b"#!")


def _scan(path: str, data: bytes) -> dict:
    """Return what one file points at."""
    if path.endswith(".py"):
        return _scan_py(data.decode("utf-8", errors="replace"))
    if b"\0" in data[:8000] or not _executable(path, data[:2]):
        return {}
    return {"tokens": sorted(set(TOKEN.findall(data.decode("utf-8", errors="replace")))), "exec": True}


def _blobs(repo: Path, tree: str) -> dict[str, str]:
    """Return path -> blob id of every file in `tree`."""
    out = _git(repo, "ls-tree", "-r", "-z", "--full-tree", tree).decode()
    files: dict[str, str] = {}
    for entry in out.split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            _mode, kind, sha = meta.split()
            if kind == "blob":
                files[path] = sha
    return files


def _kind(path: str) -> str:
    """Return what a scan of `path` depends on besides its bytes: Python or not, executable by name or not."""
    return "py" if path.endswith(".py") else f"x{int(_executable(path, b''))}"


def _scans(repo: Path, blobs: dict[str, str]) -> dict[str, dict]:
    """Return path -> scan, reading only the blobs no earlier run scanned."""
    cache_path = _common(repo) / CACHE
    try:
        cache: dict[str, dict] = json.loads(cache_path.read_text())
    except OSError, ValueError:
        cache = {}
    keyed = {p: f"{SCAN_VERSION}:{sha}:{_kind(p)}" for p, sha in blobs.items()}
    missing = sorted({(keyed[p], p) for p in blobs if keyed[p] not in cache})
    if missing:
        batch = _git(repo, "cat-file", "--batch", data="".join(f"{blobs[p]}\n" for _, p in missing).encode())
        at = 0
        for key, path in missing:
            header_end = batch.index(b"\n", at)
            size = int(batch[at:header_end].split()[2])
            cache[key] = _scan(path, batch[header_end + 1 : header_end + 1 + size])
            at = header_end + 1 + size + 1
        if len(cache) > 6 * max(len(blobs), 1):  # trim to what this tree uses
            live = set(keyed.values())
            cache = {k: v for k, v in cache.items() if k in live}
        _write(cache_path, json.dumps(cache, separators=(",", ":")))
    return {p: cache[keyed[p]] for p in blobs}


# --- names to files ------------------------------------------------------------------------------------------------


class Graph:
    """The files of a tree and the names they go by."""

    def __init__(self, paths: set[str]) -> None:
        self.paths = paths
        self.names = {p: p.rsplit("/", 1)[-1] for p in paths}
        self._tokens: dict[str, frozenset[str]] = {}
        self._strings: dict[str, frozenset[str]] = {}
        self.modules: dict[str, set[str]] = defaultdict(set)
        self.by_name: dict[str, set[str]] = defaultdict(set)
        self.dirs: dict[str, set[str]] = defaultdict(set)  # dir path -> files under it
        self.dir_names: dict[str, set[str]] = defaultdict(set)  # dir basename -> dir paths
        for path in paths:
            pure = PurePosixPath(path)
            self.by_name[pure.name].add(path)
            for parent in pure.parents:
                if str(parent) != ".":
                    self.dirs[str(parent)].add(path)
                    self.dir_names[parent.name].add(str(parent))
            if path.endswith(".py"):
                for name in self._module_names(path):
                    self.modules[name].add(path)
        self.tops = {name.split(".")[0] for name in self.modules}

    @staticmethod
    def _module_names(path: str) -> list[str]:
        """Return every name the file imports as: under each sys.path root, and bare for a test dir file."""
        names = []
        for root in ROOTS:
            prefix = f"{root}/" if root else ""
            if path.startswith(prefix):
                names.append(path[len(prefix) : -3].replace("/", ".").removesuffix(".__init__"))
        if path.startswith("tests/"):  # pytest's prepend mode puts each test dir on sys.path
            names.append(PurePosixPath(path).stem)
        return names

    def module(self, name: str) -> set[str]:
        """Return the files importing `name` loads: the module and every parent package."""
        found: set[str] = set()
        parts = name.split(".")
        for end in range(1, len(parts) + 1):
            found |= self.modules.get(".".join(parts[:end]), set())
        return found

    def token(self, text: str) -> frozenset[str]:
        """Return the files a path-like token names (memoized: one token recurs across many files)."""
        if (hit := self._tokens.get(text)) is None:
            hit = self._tokens[text] = frozenset(self._token(text))
        return hit

    def _token(self, text: str) -> set[str]:
        """Return the files a token names: a path or its suffix, a basename, a dir path (with a slash), a glob pattern."""
        tok = text.strip().removeprefix("./").strip("/")
        if not tok or tok in (".", ".."):
            return set()
        if any(c in tok for c in GLOB):
            if sum(c.isalnum() for c in tok) < 2 or "\\" in tok:  # "*", "\\s*": a regex or a bare wildcard
                return set()
            match = re.compile(fnmatch.translate(tok)).match
            return {p for p in self.paths if match(p) or match(self.names[p])}
        name = PurePosixPath(tok).name
        found = {p for p in self.by_name.get(name, ()) if p == tok or p.endswith("/" + tok)}
        for alias in ALIASES.get(tok, ()):
            found |= self.by_name.get(alias, set())
        # A directory is named by a path to it ("server/todoimpl") or by its trailing-slash form ("scripts/").
        # A bare word ("scripts", "stall") is a name only: it never pulls in every file of a directory (T2656).
        if "/" in tok or text.strip().endswith("/"):
            for d in self.dir_names.get(name, ()):
                if d == tok or d.endswith("/" + tok):
                    found |= self.dirs[d]
        return found

    def string(self, text: str) -> frozenset[str]:
        """Return the files a string literal names: the whole string as a path, dotted modules and path tokens
        (with a slash or a dot) inside it (memoized).
        """
        if (hit := self._strings.get(text)) is not None:
            return hit
        found = set(self.token(text)) if "\n" not in text and len(text) < 300 else set()
        for match in DOTTED.findall(text):
            if match.split(".")[0] in self.tops:
                found |= self.module(match)
        found |= self.modules.get(text, set())
        for tok in TOKEN.findall(text):
            if tok != text and ("/" in tok or "." in tok):
                found |= self.token(tok)
        hit = self._strings[text] = frozenset(found)
        return hit


def _package(path: str) -> str:
    """Return the dotted package a module file sits in, under its first matching root."""
    for root in ROOTS:
        prefix = f"{root}/" if root else ""
        if path.startswith(prefix):
            return ".".join(path[len(prefix) : -3].split("/")[:-1])
    return ""


def imports(graph: Graph, path: str, scan: dict) -> set[str]:
    """Return the repo files `path` imports directly (every parent package too)."""
    out: set[str] = set()
    for level, module, names in scan.get("imports", ()):
        if level:
            base = _package(path).split(".") if _package(path) else []
            base = base[: len(base) - (level - 1)] if level > 1 else base
            module = ".".join([*base, module] if module else base)
        out |= graph.module(module) if module else set()
        for name in names:
            out |= graph.module(f"{module}.{name}" if module else name)
    if scan.get("dynamic"):
        out |= {p for p in graph.dirs.get(str(PurePosixPath(path).parent), ()) if p.endswith(".py")}
    out.discard(path)
    return out


def mentions(graph: Graph, scan: dict) -> set[str]:
    """Return the files a file names in its string literals or (an executable text file) its tokens."""
    out: set[str] = set()
    for text in scan.get("strings", ()):
        out |= graph.string(text)
    for tok in scan.get("tokens", ()):
        if "/" in tok or "." in tok or tok in ALIASES:
            out |= graph.token(tok)
    return out


def _is_test(path: str) -> bool:
    """Tell whether pytest collects `path` as a test file."""
    pure = PurePosixPath(path)
    return path.startswith("tests/") and pure.name.startswith("test_") and pure.suffix == ".py"


# --- the record ----------------------------------------------------------------------------------------------------


def _deps_dir(repo: Path) -> Path:
    return _common(repo) / DEPS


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
    _write(folder / f"{tree}.json", json.dumps({"units": names, "tests": tests}, separators=(",", ":")))
    old = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[KEEP_DEPS:]
    for path in old:
        path.unlink(missing_ok=True)
    remember(repo, "deps", tree)


def baseline(repo: Path, tree: str) -> tuple[str, list[str]] | None:
    """Return the recorded green tree nearest `tree` and the paths that differ."""
    folder = _deps_dir(repo)
    have = {p.stem for p in folder.glob("*.json")} if folder.is_dir() else set()
    return nearest(repo, [t for t in _history(repo, "deps") if t in have], tree)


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
    blobs = _blobs(repo, tree)
    scans = _scans(repo, blobs)
    changed = set(diff)
    old_blobs = {p: s for p, s in _blobs(repo, base).items() if p in changed}
    old_scans = _scans(repo, old_blobs) if old_blobs else {}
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
    spread = {p for p in semantic if not _is_test(p)}  # a changed test file reruns itself, not all naming it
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
    for test in sorted(p for p in blobs if _is_test(p)):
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
        f"make fast: {len(files)} of {sum(1 for t in _blobs(repo, tree) if _is_test(t))} test files reach the change"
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
    return _common(repo) / "fast-chunks" / tree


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
    _write(folder / f"{number}.json", json.dumps({t: sorted(u) for t, u in got.items()}))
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
    tests = {t for t in _blobs(repo, tree) if _is_test(t)}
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
