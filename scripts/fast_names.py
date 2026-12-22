"""Names in a file to the files of a tree they point at (scripts/fast_affected.py imports this)."""

from __future__ import annotations

import fnmatch
import re
from collections import defaultdict
from pathlib import PurePosixPath

from fast_scan import DOTTED, GLOB, TOKEN

ROOTS = ("server", "scripts", "tests/shims", "deploy", "")  # pytest's pythonpath plus the rootdir
ALIASES = {"make": ("Makefile",)}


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


def is_test(path: str) -> bool:
    """Tell whether pytest collects `path` as a test file."""
    pure = PurePosixPath(path)
    return path.startswith("tests/") and pure.name.startswith("test_") and pure.suffix == ".py"
