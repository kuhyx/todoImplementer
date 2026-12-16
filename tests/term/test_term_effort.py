"""The effort a card's session runs at, read from Claude Code's settings (term/effort.py; kuhy, 2026-12-16)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from todoimpl.term import effort


def _settings(tmp_path: Path, body: object) -> Path:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


def test_the_models_own_level_wins(tmp_path: Path) -> None:
    path = _settings(tmp_path, {"effortLevel": "high", "modelSettings": {"claude-haiku-5-5": {"effortLevel": "xhigh"}}})
    assert effort.effort_of("claude-haiku-5-5", path) == "xhigh"
    assert effort.effort_of("claude-opus-5-5", path) == "high"
    assert effort.effort_of(None, path) == "high"


@pytest.mark.parametrize(
    "body",
    [{}, [], {"effortLevel": ""}, {"effortLevel": 3}, {"modelSettings": {"claude-opus-5-5": "high"}}, {"modelSettings": []}],
)
def test_no_level_is_none(tmp_path: Path, body: object) -> None:
    assert effort.effort_of("claude-opus-5-5", _settings(tmp_path, body)) is None


def test_unreadable_settings_are_none(tmp_path: Path) -> None:
    assert effort.effort_of("claude-opus-5-5", tmp_path / "missing.json") is None
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    assert effort.effort_of("claude-opus-5-5", tmp_path / "bad.json") is None


def test_the_settings_follow_claude_config_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert effort.settings_path() == tmp_path / "settings.json"
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    assert effort.settings_path() == Path.home() / ".claude" / "settings.json"
