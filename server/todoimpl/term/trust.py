"""Trust a card's folder for Claude Code before its session starts (DOCS-term.md, "The host").

Claude Code asks "Is this a project you created or one you trust?" the first time it opens a folder, and for a
git worktree it asks for the whole repository. Its first choice is "No, exit". Nobody answers it in the card's
tmux pane, so the session hangs there with no transcript. The card looked Working for 5 h with nothing done
(7d988c9f-0, 2026-12-15, a repo triage had just made). The board picked the folder, so it trusts it the way kuhy's
"Yes" does: `projects[<path>].hasTrustDialogAccepted` in `~/.claude.json`, for the repository root and the
folder itself.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Any

from todoimpl import atomic

log = logging.getLogger("todoimpl.term")
KEY = "hasTrustDialogAccepted"
TIMEOUT = 10.0


def config_path() -> Path:
    """Claude Code's global config (`$CLAUDE_CONFIG_DIR/.claude.json`, else `~/.claude.json`)."""
    root = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(root) if root else Path.home()) / ".claude.json"


def repo_root(cwd: Path) -> Path | None:
    """Return the main checkout of the repository `cwd` is in (a worktree's too), None outside git."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv
            ["git", "-C", str(cwd), "rev-parse", "--path-format=absolute", "--git-common-dir"],  # noqa: S607
            capture_output=True, text=True, timeout=TIMEOUT, check=False,
        )  # fmt: skip
    except OSError, subprocess.SubprocessError:
        return None
    common = done.stdout.strip()
    if done.returncode != 0 or not common:
        return None
    path = Path(common)
    return path.parent if path.name == ".git" else path


def ensure(cwd: Path, path: Path | None = None) -> list[str]:
    """Mark `cwd` and its repository root trusted; return the paths it added ([] when all were trusted).

    Never raises: a config it cannot read or write leaves the session to show the dialog, which the term
    status then reports as blocked (`term/status.py`).
    """
    path = path or config_path()
    wanted = [str(p) for p in dict.fromkeys([repo_root(cwd), cwd]) if p is not None]
    try:
        text = path.read_text(encoding="utf-8")
        data: Any = json.loads(text)
    except OSError, ValueError:
        return []
    if not isinstance(data, dict):
        return []
    projects = data.setdefault("projects", {})
    if not isinstance(projects, dict):
        return []
    added = []
    for folder in wanted:
        entry = projects.setdefault(folder, {})
        if isinstance(entry, dict) and entry.get(KEY) is not True:
            entry[KEY] = True
            added.append(folder)
    if not added:
        return []
    try:  # Claude Code re-reads the file before each write, so a session's next save keeps these keys
        atomic.write_text(path, json.dumps(data, indent=2, ensure_ascii=False), mode=path.stat().st_mode & 0o777)
    except OSError as exc:
        log.warning("could not trust %s in %s: %s", added, path, exc)
        return []
    log.info("trusted %s for Claude Code", added)
    return added
