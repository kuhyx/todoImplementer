"""A card's session starts on kuhy's temporary default, and a live one follows it at the next message (4789e9db-0)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from todoimpl import effortpick, modelpick, runoverride
from todoimpl.board import state as store
from todoimpl.board.state import RunState
from todoimpl.credits import setting
from todoimpl.term import creditrepl, deliver, driver, host, inputbox, keys, runon, shellpane, status

if TYPE_CHECKING:
    from pathlib import Path

OPUS, HAIKU = "claude-opus-5-6", modelpick.resolve("haiku")


@pytest.fixture
def typed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """A live session at rest; returns what the board types into it."""
    out: list[str] = []
    claude = tmp_path / "claude"
    claude.mkdir()
    levels = {"effortLevel": "high", "modelSettings": {OPUS: {"effortLevel": "xhigh"}}}
    (claude / "settings.json").write_text(json.dumps(levels), encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude))
    monkeypatch.setattr(inputbox, "ready", lambda _card: True)
    (tmp_path / status.FILE).write_text(json.dumps({"session_id": "s1"}), encoding="utf-8")
    monkeypatch.setattr(shellpane, "clear", lambda _card: False)
    monkeypatch.setattr(host, "alive", lambda _card: True)
    monkeypatch.setattr(status, "read", lambda *_a, **_k: status.View("finished"))
    monkeypatch.setattr(keys, "send", lambda _card, text: out.append(text))
    monkeypatch.setattr(keys, "model", lambda _card, name: out.append(f"/model {name}"))
    monkeypatch.setattr(keys, "effort", lambda _card, level: out.append(f"/effort {level}"))
    monkeypatch.setattr(keys, "default_model", lambda: "opus[1m]")
    return out


def _state(**extra: object) -> RunState:
    return RunState(task_id="c1", stage="term", started_at=0.0, extra=dict(extra))


def test_a_session_starts_on_it(tmp_path: Path) -> None:
    assert driver.session_line(_state(), tmp_path, resume="s1") == "claude --resume s1"
    runoverride.save(HAIKU, "low", None, 0.0)
    assert driver.session_line(_state(), tmp_path, resume="s1") == f"claude --model {HAIKU} --effort low --resume s1"
    assert runon.given(_state(), tmp_path) == (HAIKU, "low")
    pinned = _state(**{modelpick.PIN: OPUS, effortpick.PIN: "max"})
    assert driver.session_line(pinned, tmp_path, resume="s1") == f"claude --model {OPUS} --effort max --resume s1"


def test_a_live_session_follows_it_once_and_goes_back(tmp_path: Path, typed: list[str]) -> None:
    st = _state()  # started before the board kept `run-on.json`
    deliver.deliver(st, tmp_path, "c1", "one")
    runoverride.save(HAIKU, "low", None, 0.0)
    deliver.deliver(st, tmp_path, "c1", "two")
    deliver.deliver(st, tmp_path, "c1", "three")
    runoverride.save("default", "default", None, 0.0)
    deliver.deliver(st, tmp_path, "c1", "four")
    assert typed == ["one", f"/model {HAIKU}", "/effort low", "two", "three", "/model opus[1m]", "/effort xhigh", "four"]


@pytest.mark.parametrize("kind", ["working", "permission", "blocked", "limit", "lost"])
def test_no_command_is_typed_mid_turn_or_at_a_dialog(
    tmp_path: Path, typed: list[str], monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    runoverride.save(HAIKU, "default", None, 0.0)
    monkeypatch.setattr(status, "read", lambda *_a, **_k: status.View(kind))
    deliver.deliver(_state(), tmp_path, "c1", "go on")
    assert typed == ["go on"]
    monkeypatch.setattr(status, "read", lambda *_a, **_k: status.View("needs"))
    deliver.deliver(_state(), tmp_path, "c1", "later")
    assert typed == ["go on", f"/model {HAIKU}", "/effort high", "later"]


def test_a_cards_own_pick_is_left_alone(tmp_path: Path, typed: list[str]) -> None:
    runoverride.save(HAIKU, "low", None, 0.0)
    deliver.deliver(_state(**{modelpick.PIN: OPUS, effortpick.PIN: "max"}), tmp_path, "c1", "go on")
    assert typed == ["go on"]


def test_a_model_alone_brings_the_level_his_settings_give_it(tmp_path: Path, typed: list[str]) -> None:
    runoverride.save(OPUS, "default", None, 0.0)
    deliver.deliver(_state(), tmp_path, "c1", "go on")
    assert typed == [f"/model {OPUS}", "/effort xhigh", "go on"]


def test_nothing_is_typed_behind_a_draft_or_an_open_dialog(
    tmp_path: Path, typed: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    runoverride.save(HAIKU, "low", None, 0.0)
    monkeypatch.setattr(inputbox, "ready", lambda _card: False)
    deliver.deliver(_state(), tmp_path, "c1", "go on")
    assert typed == ["go on"]
    assert runon.given(_state(), tmp_path) == (None, None)  # it switches at a later message


def test_the_credit_repl_goes_back_to_the_credits_model(
    tmp_path: Path, typed: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(inputbox, "ready", lambda _card: False)  # the REPL draws no input box
    runon.started(tmp_path, HAIKU, "low", repl=True)
    deliver.deliver(_state(), tmp_path, "c1", "go on")
    usual = setting.model()
    assert typed == [f"/model {usual}", "/effort high", "go on"]
    runon.started(tmp_path, None, None)  # a later session on the plan
    assert not (tmp_path / runon.REPL).exists()


def test_the_repls_handoff_takes_what_the_card_runs_on_now(tmp_path: Path) -> None:
    run_dir = tmp_path / "c1"
    store.save(run_dir, _state())
    runoverride.save(HAIKU, "low", None, 0.0)
    ns = creditrepl.parse(["--root", str(tmp_path), "--card", "c1", "--run-dir", str(run_dir),
                           "--pin", HAIKU, "--effort", "low", "--resume", "s1"])  # fmt: skip
    runon.started(run_dir, HAIKU, "low", repl=True)
    runoverride.save("default", "default", None, 0.0)  # over while the session ran on the credits
    repl = creditrepl.Repl(ns, lambda _text: None)
    repl.hand_to_plan("/plan", None)
    assert repl.handoff == ["zsh", "-ic", "claude --resume s1"]
    assert not (run_dir / runon.REPL).exists()
    assert runon.given(_state(), run_dir) == (None, None)
