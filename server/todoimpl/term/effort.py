"""The reasoning effort a card's Claude Code session runs at (kuhy, 2026-12-16: "I do not see info about what effort
the model is using"; shown beside the model picker of the drawer).

A card's session is an interactive `claude` in tmux (`term/host.claude_line`) started with no `--effort`, so Claude
Code takes it from kuhy's `~/.claude/settings.json`: the model's own `modelSettings.<model>.effortLevel`, else the
top-level `effortLevel`. Unreadable settings or no level at all: None (the drawer shows nothing).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def settings_path() -> Path:
    """Return Claude Code's user settings file (`$CLAUDE_CONFIG_DIR` when set, as claude reads it)."""
    root = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(root) if root else Path.home() / ".claude") / "settings.json"


def _level(table: Any) -> str | None:  # noqa: ANN401 - parsed JSON
    level = table.get("effortLevel") if isinstance(table, dict) else None
    return level if isinstance(level, str) and level else None


def effort_of(model: str | None, path: Path | None = None) -> str | None:
    """Return the effort a session of `model` (a model id such as claude-sonnet-5-5) runs at, else None."""
    try:
        settings = json.loads((path or settings_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(settings, dict):
        return None
    per_model = settings.get("modelSettings")
    own = per_model.get(model) if model and isinstance(per_model, dict) else None
    return _level(own) or _level(settings)
