"""`tokens_dart.handle`: the Dart program answers when it is built, else the Python router."""

from http import HTTPStatus
from pathlib import Path

import pytest
from todoimpl.http import tokens_dart
from todoimpl.tokens_api import paths, router


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a home folder under a test root; the Python router only says its name."""
    monkeypatch.setenv(paths.ROOT_ENV, str(tmp_path))
    monkeypatch.setenv("HOME", "/home/tester")
    monkeypatch.setattr(router, "handle", lambda path, _query: (HTTPStatus.OK, {"python": path}))
    return tmp_path / "home/tester"


def _program(home: Path, body: str) -> None:
    program = home / tokens_dart.PROGRAM
    program.parent.mkdir(parents=True, exist_ok=True)
    program.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
    program.chmod(0o755)


def test_the_program_answers_once_it_is_built(home: Path) -> None:
    assert tokens_dart.handle("/api/tokens", "a=b") == (200, {"python": "/api/tokens"})
    _program(home, """printf '{"status": 404, "body": {"error": "%s %s"}}' "$4" "$5" """)
    assert tokens_dart.handle("/api/tokens/x", "a=b") == (404, {"error": "/api/tokens/x a=b"})
    side = home / tokens_dart.SIDE
    side.parent.mkdir(parents=True)
    side.touch()
    assert tokens_dart.handle("/api/tokens/x", "a=b") == (200, {"python": "/api/tokens/x"})


@pytest.mark.parametrize("body", ["echo broken >&2; exit 3", "echo no json", "echo '{}'"])
def test_python_answers_when_the_program_fails(
    home: Path, body: str, caplog: pytest.LogCaptureFixture
) -> None:
    _program(home, body)
    assert tokens_dart.handle("/api/tokens", "") == (200, {"python": "/api/tokens"})
    assert "token_api failed" in caplog.text
