"""Open in terminal (term/opener.py): a Terminator window on the card's session, refused with no display."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl.board import actions
from todoimpl.board.state import RunState
from todoimpl.board.status import Status
from todoimpl.http import bodies
from todoimpl.relay import kinds
from todoimpl.term import host, opener

if TYPE_CHECKING:
    from pathlib import Path


def test_display_is_the_first_x_socket_and_none_without_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(opener, "X_SOCKETS", tmp_path / "x11")
    assert opener.display() is None
    (tmp_path / "x11").mkdir()
    assert opener.display() is None  # the night lockdown: lightdm and X are gone
    (tmp_path / "x11" / "X1").touch()
    (tmp_path / "x11" / "X0").touch()
    assert opener.display() == ":0"


def test_the_window_is_its_own_user_unit_running_the_attach_command() -> None:
    argv = opener.argv("abc-0", ":0")
    assert argv[:4] == ["systemd-run", "--user", "--quiet", "--collect"]
    assert argv[4].startswith("--unit=todoimpl-open-ti-abc-0-")
    assert "--setenv=DISPLAY=:0" in argv
    assert argv[-5:] == ["terminator", "--title", "ti-abc-0", "-e", host.attach_command("abc-0")]


def test_no_display_refuses_with_the_lockdown_reason(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(opener, "X_SOCKETS", tmp_path)
    with pytest.raises(RuntimeError, match="night lockdown"):
        opener.open_window("abc-0")


def test_open_is_a_pc_only_click_the_relay_never_routes() -> None:
    assert "open" in bodies.ACTIONS
    assert "task_open" not in kinds.ROUTED


def test_a_term_card_offers_open_and_greys_it_out_with_no_display(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = RunState(task_id="abc12345-0", stage="term")
    monkeypatch.setattr(opener, "X_SOCKETS", tmp_path)
    (tmp_path / "X0").touch()
    shown = {a.id: a for a in actions._session(run, Status.FINISHED)}
    assert shown["open"].enabled
    (tmp_path / "X0").unlink()
    off = {a.id: a for a in actions._session(run, Status.FINISHED)}["open"]
    assert (off.enabled, off.reason) == (False, opener.NO_DISPLAY)
