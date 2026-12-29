"""A turn that the plan limit or an API error stopped (DOCS-term-status.md)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from test_term_status import NOW, _reply, _session, _user
from todoimpl.term import lastturn, status

if TYPE_CHECKING:
    from pathlib import Path


def test_the_plan_limit(tmp_path: Path) -> None:
    limit = _reply("You've hit your weekly limit · resets 10am", isApiErrorMessage=True, error="rate_limit")
    view = status.read(_session(tmp_path, [_user("do it"), limit]), alive=True, now=NOW)
    assert view.kind == "limit"


def test_a_limit_the_session_went_on_from_is_working(tmp_path: Path) -> None:
    """Seen live on 1a0b134a-0: the reset's auto-continue is a meta prompt; the card kept "plan limit"."""
    limit = _reply("You've hit your weekly limit · resets 10am", isApiErrorMessage=True, error="rate_limit")
    resumed = _user("Your claude.ai usage limit has reset. Continue the task.", meta=True)
    records = [_user("do it"), limit, resumed, _reply("Picking up where I left off.")]
    assert status.read(_session(tmp_path, records), alive=True, now=NOW).kind == "working"
    (tmp_path / "w").mkdir()
    waiting = [_user("do it"), limit, _user("<task-notification>bg done</task-notification>")]
    assert status.read(_session(tmp_path / "w", waiting), alive=True, now=NOW).kind == "limit"


def test_6cf0c979_an_api_error_ends_the_turn(tmp_path: Path) -> None:
    """kuhy, 2026-12-29: each turn died on a 400, the card said Working and Done was off."""
    text = "API Error: 400 Tool reference 'EndConversation' not found in available tools"
    error = _reply(text, isApiErrorMessage=True, error="unknown")
    run = _session(tmp_path, [_user("close this session"), _reply("Will do."), error, {"type": "last-prompt"}])
    view = status.read(run, alive=True, now=NOW)
    assert view.kind == "needs" and text in view.text
    assert lastturn.open_turn(view.transcript)  # a reboot still tells it to go on
    (tmp_path / "w").mkdir()
    again = [_user("close this session"), error, _user("try again"), _reply("On it.")]
    assert status.read(_session(tmp_path / "w", again), alive=True, now=NOW).kind == "working"
