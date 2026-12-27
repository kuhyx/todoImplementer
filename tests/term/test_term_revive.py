"""After a reboot a terminal card's session resumes in its pane; a deploy, a quit or Done leave it (DOCS-term.md)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest
from todoimpl.board import autorun
from todoimpl.board import state as store
from todoimpl.board.state import RunState
from todoimpl.term import host, lastturn, revive

if TYPE_CHECKING:
    from pathlib import Path

SID = "76135eda-40a2-41e2-a430-da388312c31c"


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Record each tmux start as (card, claude line); no card has a tmux session (the server came back empty)."""
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(host, "exists", lambda _card: False)
    monkeypatch.setattr(host, "start", lambda card, _cwd, _run, line: calls.append((card, line)))
    return calls


def _card(root: Path, card: str, stage: str = "term", **term: Any) -> None:
    run_dir = root / card
    run_dir.mkdir()
    store.save(run_dir, RunState(card, stage, worktree=str(run_dir)))
    (run_dir / "term.json").write_text(json.dumps({"session_id": SID, **term}), encoding="utf-8")


def test_an_idle_card_resumes_and_one_cut_mid_turn_is_told_to_carry_on(tmp_path: Path, started: list) -> None:
    _card(tmp_path, "aaaaaaaa-0", prompt_at=10.0, stop_at=20.0)
    _card(tmp_path, "bbbbbbbb-0", prompt_at=30.0, stop_at=20.0)
    seen: list[tuple[str, dict[str, Any]]] = []
    back = revive.revive(tmp_path, lambda card, event: seen.append((card, event)), 1.0)
    assert back == ["aaaaaaaa-0", "bbbbbbbb-0"]
    assert started[0] == ("aaaaaaaa-0", f"claude --resume {SID}")
    assert started[1][1].startswith(f"claude --resume {SID} ")
    assert "restarted" in started[1][1]
    assert "background is gone" in started[1][1]  # nothing else tells it that its builds and servers ended
    assert [card for card, _ in seen] == back


def test_a_turn_the_cap_stopped_stays_stopped_after_a_reboot(tmp_path: Path, started: list) -> None:
    _card(tmp_path, "aaaaaaaa-0", prompt_at=30.0)
    st = store.load(tmp_path / "aaaaaaaa-0")
    assert st is not None
    st.extra[autorun.KEY] = {"halted": 40.0}
    store.save(tmp_path / "aaaaaaaa-0", st)
    assert revive.revive(tmp_path, lambda *_a: None, 500.0) == ["aaaaaaaa-0"]
    assert started == [("aaaaaaaa-0", f"claude --resume {SID}")]
    st = store.load(tmp_path / "aaaaaaaa-0")
    assert st is not None and st.extra[autorun.KEY] == {"halted": 500.0}


def test_a_turn_his_no_stopped_is_not_told_to_carry_on(
    tmp_path: Path, started: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    _card(tmp_path, "aaaaaaaa-0", prompt_at=30.0)
    monkeypatch.setattr(lastturn, "declined", lambda _transcript: True)
    assert revive.revive(tmp_path, lambda *_a: None, 500.0) == ["aaaaaaaa-0"]
    assert started == [("aaaaaaaa-0", f"claude --resume {SID}")]


def test_a_live_pane_a_quit_claude_or_another_stage_stay_as_they_are(
    tmp_path: Path, started: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    _card(tmp_path, "aaaaaaaa-0", end_reason="prompt_input_exit", ended_at=5.0)  # he quit it himself
    _card(tmp_path, "bbbbbbbb-0", stage="done")  # Done ended the stage
    _card(tmp_path, "cccccccc-0")  # a deploy: tmux kept its session
    monkeypatch.setattr(host, "exists", lambda card: card == "cccccccc-0")
    assert revive.revive(tmp_path, lambda *_a: None, 1.0) == []
    assert started == []


def test_a_card_that_fails_to_start_does_not_stop_the_others(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _card(tmp_path, "aaaaaaaa-0")
    _card(tmp_path, "bbbbbbbb-0")
    monkeypatch.setattr(host, "exists", lambda _card: False)

    def start(card: str, *_a: object) -> None:
        if card == "aaaaaaaa-0":
            msg = "tmux could not start"
            raise RuntimeError(msg)

    monkeypatch.setattr(host, "start", start)
    assert revive.revive(tmp_path, lambda *_a: None, 1.0) == ["bbbbbbbb-0"]
