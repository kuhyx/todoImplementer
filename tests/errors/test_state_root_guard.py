"""A test never reaches kuhy's real `~/.local/state/app-errors`, whatever the env says (T2687 test pollution).

Live records with a clock of 1000.0 (`parse-miss`, `slow-gate-test-s3`: 1970-01-01T00:16:40) came from tests that
filed into the real store while tests/conftest.py's redirect was not in force. The state root now refuses
the real directory in any process that has pytest loaded, so such a run fails instead of writing.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from todoimpl.errors import sources
from todoimpl.stall import report, slowstep

if TYPE_CHECKING:
    from pathlib import Path


def _records() -> list[dict[str, str]]:
    return json.loads(report.path().read_text("utf-8"))["errors"]


def _real(monkeypatch: pytest.MonkeyPatch) -> Path:
    """Undo the redirects of tests/conftest.py: no env root, HOME is the passwd home again."""
    real = sources.real_state_base().parent.parent
    monkeypatch.delenv("TODOIMPL_ERROR_STATE_ROOT")
    monkeypatch.setenv("HOME", str(real))
    return real


def test_the_default_root_under_pytest_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _real(monkeypatch)
    with pytest.raises(RuntimeError, match="real error state"):
        sources.state_base()


def test_naming_the_real_root_by_env_is_refused_too(monkeypatch: pytest.MonkeyPatch) -> None:
    real = _real(monkeypatch)
    monkeypatch.setenv("TODOIMPL_ERROR_STATE_ROOT", str(real / ".local" / "state"))
    with pytest.raises(RuntimeError, match="real error state"):
        sources.state_base()


def test_the_writers_stop_before_touching_the_real_store(monkeypatch: pytest.MonkeyPatch) -> None:
    _real(monkeypatch)
    with pytest.raises(RuntimeError, match="real error state"):
        report.file("parse-miss", "a turn's reply had no tag", 1000.0, kind="board.parse")
    with pytest.raises(RuntimeError, match="real error state"):
        slowstep.file("kuhyx/kartka", "gate-test-s3", "card x quiet 70 s: gate step over 60 s", 1000.0)


def test_a_temp_root_and_a_temp_home_are_fine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TODOIMPL_ERROR_STATE_ROOT", str(tmp_path / "state"))
    assert sources.state_base() == tmp_path / "state"
    monkeypatch.delenv("TODOIMPL_ERROR_STATE_ROOT")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert sources.state_base() == tmp_path / "home" / ".local" / "state"


def test_a_board_error_without_a_message_does_not_borrow_the_stall_wording() -> None:
    report.file("parse-miss", "a turn's reply had no tag", 1.8e9, kind="board.parse")
    (record,) = _records()
    assert record["message"] == "board.parse: parse-miss"
    report.file("stall-model", "d", 1.8e9)
    stall = next(r for r in _records() if r["signature"] == "stall-model")
    assert stall["message"] == "a running card had no activity for over 60 s (model)"
