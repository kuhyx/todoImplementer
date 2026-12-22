"""What one file of a tree holds: its imports, the names its text points at, its unit hashes (fast_affected.py)."""

from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path, PurePosixPath

from fast_trees import common, git, write

CACHE = "fast-affected-cache.json"  # per blob: its imports, the names its text points at, its unit hashes
EXEC_SUFFIXES = (".sh", ".bash", ".yaml", ".yml", ".service", ".timer", ".toml", ".cfg", ".ini")
EXEC_NAMES = frozenset({"Makefile", "package.json"})
TOKEN = re.compile(r"[\w.*?/-]+")
GLOB = "*?"
DOTTED = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+")
MODULE = "<module>"
SCAN_VERSION = 2  # bump when a scan's shape changes: old cache entries are rescanned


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


def blobs_of(repo: Path, tree: str) -> dict[str, str]:
    """Return path -> blob id of every file in `tree`."""
    out = git(repo, "ls-tree", "-r", "-z", "--full-tree", tree).decode()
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


def scans_of(repo: Path, blobs: dict[str, str]) -> dict[str, dict]:
    """Return path -> scan, reading only the blobs no earlier run scanned."""
    cache_path = common(repo) / CACHE
    try:
        cache: dict[str, dict] = json.loads(cache_path.read_text())
    except OSError, ValueError:
        cache = {}
    keyed = {p: f"{SCAN_VERSION}:{sha}:{_kind(p)}" for p, sha in blobs.items()}
    missing = sorted({(keyed[p], p) for p in blobs if keyed[p] not in cache})
    if missing:
        batch = git(repo, "cat-file", "--batch", data="".join(f"{blobs[p]}\n" for _, p in missing).encode())
        at = 0
        for key, path in missing:
            header_end = batch.index(b"\n", at)
            size = int(batch[at:header_end].split()[2])
            cache[key] = _scan(path, batch[header_end + 1 : header_end + 1 + size])
            at = header_end + 1 + size + 1
        if len(cache) > 6 * max(len(blobs), 1):  # trim to what this tree uses
            live = set(keyed.values())
            cache = {k: v for k, v in cache.items() if k in live}
        write(cache_path, json.dumps(cache, separators=(",", ":")))
    return {p: cache[keyed[p]] for p in blobs}
