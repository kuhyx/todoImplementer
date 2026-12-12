"""A server on a scratch run root refuses to start while repos resolve to kuhy's real ~/src."""

from pathlib import Path

import pytest
from todoimpl.http import main as http_main
from todoimpl.http import sandboxguard


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    real = tmp_path / "kuhy"
    (real / "src").mkdir(parents=True)
    monkeypatch.setattr(sandboxguard, "real_home", lambda: real)
    monkeypatch.setenv("HOME", str(real))
    monkeypatch.delenv("TODOIMPL_SRC", raising=False)
    return real


def test_the_live_board_starts(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TODOIMPL_HOME", raising=False)
    assert sandboxguard.refusal() is None


def test_a_scratch_root_on_the_real_src_is_refused(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TODOIMPL_HOME", str(home / ".cache" / "todoImplementer" / "21b9c44a-0" / "lc" / "home2"))
    assert "kuhy's checkouts" in (sandboxguard.refusal() or "")
    monkeypatch.setenv("TODOIMPL_SRC", str(home / "src" / "testsAndMisc"))  # still under the real ~/src
    assert sandboxguard.refusal() is not None
    assert http_main.main([]) == 2


def test_a_scratch_root_with_its_own_src_starts(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TODOIMPL_HOME", str(tmp_path / "sandbox" / "root"))
    monkeypatch.setenv("TODOIMPL_SRC", str(tmp_path / "sandbox" / "src"))
    assert sandboxguard.refusal() is None


def test_a_scratch_home_alone_is_sealed(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TODOIMPL_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "scratch"))  # run root and src both move with HOME
    assert sandboxguard.refusal() is None
