"""Which GitHub workflow turns a pushed commit into an APK release (T2686, DOCS-landing-deploy.md).

A workflow counts when its file names an `.apk` and publishes a release (`gh release create` or `upload`,
or an `action-gh-release` step), and its `on: push` filter takes the shipped commit: the branch is in
`branches` (or none are) and not in `branches-ignore`; a trigger with only `tags` / `tags-ignore` is not
taken, as GitHub runs it for tag pushes only (signal-bot's `app-release.yml`, card 4fe4be84-0); and a file
the commit changed matches `paths` (or no `paths` is set) and is not only in `paths-ignore`. Only the
shipped commit's own files count (`HEAD`'s diff), as Ship pushes one squashed commit. The YAML is read line
by line (the server has no YAML library): enough for the plain filters workflows use, and a filter it
cannot read counts as no filter.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .worktree import git

if TYPE_CHECKING:
    from pathlib import Path

FOLDER = ".github/workflows"
_APK = re.compile(r"\.apk\b")
_PUBLISH = re.compile(r"\bgh release (?:create|upload)\b|action-gh-release")
_ON = re.compile(r"""^["']?(?:on|true)["']?\s*:\s*(.*)$""")  # PyYAML reads a bare `on:` as true
_KEY = re.compile(r"^(\s*)([\w-]+)\s*:\s*(.*)$")
_FILTERS = ("branches", "branches-ignore", "tags", "tags-ignore", "paths", "paths-ignore")
_APP_ID = re.compile(r"""\bapplicationId\s*=?\s*["']([\w.]+)["']""")


def _lines(text: str) -> list[str]:
    """Return the lines with comments and blank lines dropped."""
    out = []
    for line in text.splitlines():
        bare = re.sub(r"\s+#.*$", "", line).rstrip()
        if bare.strip() and not bare.lstrip().startswith("#"):
            out.append(bare)
    return out


def _depth(line: str) -> int:
    return len(line) - len(line.lstrip())


def _block(lines: list[str], at: int) -> list[str]:
    """Return the lines indented below `lines[at]`."""
    out = []
    for line in lines[at + 1 :]:
        if _depth(line) <= _depth(lines[at]) and not line.lstrip().startswith("- "):
            break
        out.append(line)
    return out


def _items(inline: str, below: list[str]) -> list[str]:
    """Return a YAML list given inline (`[a, b]`, `a`) or as `- a` lines below its key."""
    raw = (
        inline.strip("[] ").split(",")
        if inline
        else [ln.strip()[2:] for ln in below if ln.strip()[:2] == "- "]
    )
    return [item.strip().strip("'\"") for item in raw if item.strip()]


def push_filters(text: str) -> dict[str, list[str]] | None:
    """Return the `on: push` filters of a workflow (key: patterns), None when a push does not start it."""
    lines = _lines(text)
    for i, line in enumerate(lines):
        found = _ON.match(line)
        if found is None or _depth(line):
            continue
        if inline := found.group(1).strip():  # `on: push` or `on: [push, workflow_dispatch]`
            return {} if "push" in _items(inline, []) else None
        on = _block(lines, i)
        for j, sub in enumerate(on):
            key = _KEY.match(sub)
            if key is None or key.group(2) != "push" or _depth(sub) != _depth(on[0]):
                continue
            push, filters = _block(on, j), dict[str, list[str]]()
            for k, row in enumerate(push):
                inner = _KEY.match(row)
                if inner is not None and inner.group(2) in _FILTERS:
                    filters[inner.group(2)] = _items(inner.group(3), _block(push, k))
            return filters
        return None
    return None


def _glob(pattern: str) -> re.Pattern[str]:
    """Return GitHub's filter glob as a regex: `**` crosses folders, `*` and `?` do not."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        else:
            ch = pattern[i]
            out, i = out + ("[^/]*" if ch == "*" else "[^/]" if ch == "?" else re.escape(ch)), i + 1
    return re.compile(f"^{out}$")


def _matches(patterns: list[str], name: str) -> bool:
    """Say whether `name` is in `patterns`; a later `!pattern` takes it back out."""
    taken = False
    for pattern in patterns:
        negated = pattern.startswith("!")
        if _glob(pattern.removeprefix("!")).match(name):
            taken = not negated
    return taken


def takes(filters: dict[str, list[str]], branch: str, changed: list[str]) -> bool:
    """Say whether a push of `changed` files to `branch` passes the workflow's push filters."""
    if (filters.get("tags") or filters.get("tags-ignore")) and not (
        filters.get("branches") or filters.get("branches-ignore")
    ):
        return False  # GitHub starts a tag-filtered push trigger for tag pushes only, not for a branch push
    if (branches := filters.get("branches")) and not _matches(branches, branch):
        return False
    if (skipped := filters.get("branches-ignore")) and _matches(skipped, branch):
        return False
    if paths := filters.get("paths"):
        return any(_matches(paths, name) for name in changed)
    if ignored := filters.get("paths-ignore"):
        return not all(_matches(ignored, name) for name in changed)
    return True


def changed(wt: Path) -> list[str]:
    """Return the files the worktree's HEAD commit changed (a root commit: all of them)."""
    out = git(wt, "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", "HEAD", check=False).stdout
    return [line for line in out.splitlines() if line]


def release_workflow(wt: Path, branch: str) -> str | None:
    """Return the file name of the workflow that publishes an APK release of HEAD, else None."""
    folder = wt / FOLDER
    if not folder.is_dir():
        return None
    files: list[str] | None = None
    for path in sorted([*folder.glob("*.yml"), *folder.glob("*.yaml")]):
        text = path.read_text(encoding="utf-8", errors="replace")
        if not (_APK.search(text) and _PUBLISH.search(text)) or (filters := push_filters(text)) is None:
            continue
        files = changed(wt) if files is None else files
        if takes(filters, branch, files):
            return path.name
    return None


def package(wt: Path, workflow: str | None = None) -> str | None:
    """Return the app's applicationId from its `android/app/build.gradle(.kts)`, None when there is none.

    The app may sit up to three folders deep (screen-locker: `stronglift_replacement/workout_app/android`,
    card d3142f69-0, 2026-12-07); dot folders (`.claude/worktrees`) and build output are skipped. With
    several apps, the one whose folder the release `workflow` names (`working-directory`) wins, else the
    shallowest.
    """
    found: list[tuple[bool, int, str, str]] = []
    text = _workflow_text(wt, workflow)
    for depth in range(4):
        for path in sorted(wt.glob("*/" * depth + "android/app/build.gradle*")):
            rel = path.relative_to(wt)
            if any(part.startswith(".") or part in _SKIP for part in rel.parts[:-3]):
                continue
            if app := _APP_ID.search(path.read_text(encoding="utf-8", errors="replace")):
                folder = rel.parents[2].as_posix()
                named = folder != "." and folder in text
                found.append((not named, depth, folder, app.group(1)))
    return min(found)[3] if found else None


_SKIP = frozenset({"build", "node_modules"})


def _workflow_text(wt: Path, workflow: str | None) -> str:
    path = wt / ".github" / "workflows" / (workflow or "")
    return path.read_text(encoding="utf-8", errors="replace") if workflow and path.is_file() else ""
