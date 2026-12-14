"""A model pick puts kuhy's saved default back: `/model` saves it in settings.json; the card keeps it."""

from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

import pytest
from todoimpl.term import host, keys

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    path = tmp_path / ".claude" / "settings.json"
    path.parent.mkdir()
    return path


def _write(path: Path, data: dict[str, object]) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _session(monkeypatch: pytest.MonkeyPatch, path: Path, *, dialog: bool) -> list[tuple[str, ...]]:
    """Fake Claude Code: `/model x` saves x at once, or after the dialog's Enter when it has history."""
    keys_sent: list[tuple[str, ...]] = []

    def save(name: str) -> None:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        data["model"] = name
        _write(path, data)

    def send(card: str, text: str) -> None:
        keys_sent.append(("send", text))
        if not dialog:
            save(text.removeprefix("/model "))

    def run(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
        keys_sent.append(args)
        if args[0] == "send-keys":
            save("claude-haiku-5-5")
        shown = keys.CONFIRM if dialog else ""
        return subprocess.CompletedProcess(args, 0, stdout=shown, stderr="")

    monkeypatch.setattr(keys, "send", send)
    monkeypatch.setattr(host, "run", run)
    monkeypatch.setattr(host, "pane", lambda card: f"={card}")
    return keys_sent


def test_a_fresh_session_switch_puts_the_default_back(
    monkeypatch: pytest.MonkeyPatch, settings: Path
) -> None:
    _write(settings, {"env": {"A": "x — y"}, "model": "opus"})
    _session(monkeypatch, settings, dialog=False)
    keys.model("c-1", "claude-haiku-5-5", wait=5)
    assert json.loads(settings.read_text(encoding="utf-8")) == {"env": {"A": "x — y"}, "model": "opus"}
    assert "—" in settings.read_text(encoding="utf-8")  # written as Claude Code writes it, not —


def test_a_confirmed_switch_puts_the_default_back(monkeypatch: pytest.MonkeyPatch, settings: Path) -> None:
    _write(settings, {"model": "opus"})
    sent = _session(monkeypatch, settings, dialog=True)
    keys.model("c-2", "claude-haiku-5-5", wait=5)
    assert ("send-keys", "-t", "=c-2", "Enter") in sent
    assert json.loads(settings.read_text(encoding="utf-8")) == {"model": "opus"}


def test_no_saved_default_stays_none(monkeypatch: pytest.MonkeyPatch, settings: Path) -> None:
    _write(settings, {"cleanupPeriodDays": 365})
    _session(monkeypatch, settings, dialog=False)
    keys.model("c-3", "claude-haiku-5-5", wait=5)
    assert json.loads(settings.read_text(encoding="utf-8")) == {"cleanupPeriodDays": 365}


def test_no_settings_file_is_left_alone(monkeypatch: pytest.MonkeyPatch, settings: Path) -> None:
    sent: list[str] = []
    monkeypatch.setattr(keys, "send", lambda _card, text: sent.append(text))
    monkeypatch.setattr(
        host, "run", lambda *args, **_kw: subprocess.CompletedProcess(args, 0, stdout="", stderr="")
    )
    monkeypatch.setattr(host, "pane", lambda card: card)
    keys.model("c-4", "opus", wait=0.3)
    assert sent == ["/model opus"]
    assert not settings.exists()


def test_restore_waits_for_a_change_and_skips_the_same_model(settings: Path) -> None:
    _write(settings, {"model": "opus"})
    assert not keys.restore_default(settings, "opus", wait=0.2)
    _write(settings, {"model": "sonnet"})
    assert keys.restore_default(settings, "opus", wait=0.0)
    assert json.loads(settings.read_text(encoding="utf-8")) == {"model": "opus"}


def test_claude_config_dir_moves_the_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    assert keys.settings_path() == tmp_path / "cfg" / "settings.json"
