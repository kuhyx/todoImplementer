"""kuhy 2026-12-13, card c96b7ce5-0 (tutor): the free models only when Claude is out; a sign-in is Claude's.

The card's turns ran on `free-best` all evening while the weekly window was at 45 %: the daily allowance (38 %)
held the plan, so the public repo went free. One such turn ended "A: Waiting at sign-in screen (C4)" with
"kuhy needs to type the E2E passphrase on the phone now" below it, while the app sat signed in on its home
screen; only the `A:` line was read, so it reached kuhy.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest
from todoimpl.board.state import RunState
from todoimpl.credits import route
from todoimpl.prompts import standing
from todoimpl.repotask import files
from todoimpl.runner import askform, chain, devicework, freeroute
from todoimpl.usage import hold

if TYPE_CHECKING:
    from pathlib import Path

NOW = 1_800_000_000.0
RESET = NOW + 43200  # day 7: the daily allowance is 100 %, so only the 90 % and 95 % levels hold
EARLY = NOW + 6 * 86400  # day 1: the allowance is one day's share, far under 45 %

SIGN_IN_WAIT = (
    "**A: Waiting at sign-in screen (C4).**\n\nThe app is at the sign-in screen (screenshot: "
    "`C4-waiting-signin.png`, 132KB). The `eid` count in PC tutor log is currently 0.\n\n"
    "The user (kuhy) needs to type the E2E passphrase (and any account details) on the phone now. "
    "I will not read the field or screen while it's being typed."
)


def _card(root: Path, card: str, priority: str = "medium") -> RunState:
    run = root / card
    run.mkdir(parents=True)
    (run / files.PRIORITY).write_text(json.dumps({"priority": priority}))
    return RunState(card, "implement", repo="kuhyx/tutor")


@pytest.fixture
def public(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(freeroute, "eligible", lambda _st: True)


@pytest.mark.usefixtures("public")
@pytest.mark.parametrize(("used", "resets"), [(0.45, EARLY), (0.91, RESET)])
def test_a_soft_hold_keeps_a_free_able_card_on_the_plan(tmp_path: Path, used: float, resets: float) -> None:
    hold.observe(tmp_path, used, resets, NOW)
    st = _card(tmp_path, "c96b7ce5-0")
    assert hold.soft(tmp_path, NOW, "medium")
    assert chain.choose(tmp_path, NOW, st).route == route.PLAN
    assert chain.claim(tmp_path, NOW, st.task_id, st).route == route.PLAN


@pytest.mark.usefixtures("public")
def test_the_reserve_still_sends_a_public_card_free(tmp_path: Path) -> None:
    hold.observe(tmp_path, 0.96, RESET, NOW)
    st = _card(tmp_path, "c96b7ce5-0")
    assert not hold.soft(tmp_path, NOW, "medium")
    assert chain.choose(tmp_path, NOW, st).route == freeroute.FREE


def test_a_held_card_that_cannot_go_free_still_waits(tmp_path: Path) -> None:
    hold.observe(tmp_path, 0.45, EARLY, NOW)
    st = _card(tmp_path, "aaaa0001-0")
    held = chain.choose(tmp_path, NOW, st)
    assert held.route is None


@pytest.mark.parametrize(
    ("wanted", "ran"),
    [("claude-opus-5-5", hold.CAP), ("sonnet", hold.CAP), ("opus", hold.CAP), ("claude-haiku-5-5", "claude-haiku-5-5")],
)
def test_a_soft_held_turn_runs_sonnet(wanted: str, ran: str) -> None:
    assert hold.capped(wanted) == ran


def _driver(reply: str, **extra: Any) -> Any:
    st = SimpleNamespace(extra={"last_reply": reply, **extra}, task_id="c96b7ce5-0")
    return SimpleNamespace(state=st, activity=lambda _t: None, save=lambda: None)


def _res() -> Any:
    return SimpleNamespace(tag="A", is_error=False, denials=[])


def test_a_bare_sign_in_wait_goes_back_even_with_the_form_budget_spent() -> None:
    spent = {"ask_forms": {"implement": 1}, askform.RUN_KEY: askform.MAX_FORMS_RUN}
    driver = _driver(SIGN_IN_WAIT, **spent)
    assert askform.needs_form(driver, _res(), "implement")
    note = driver.state.extra["granted_note"]
    assert "adb shell input text" in note
    assert "crdt-sync/password" in note
    assert "uiautomator" in note


def test_past_its_send_backs_a_bare_sign_in_wait_goes_to_a_claude_turn() -> None:
    driver = _driver(SIGN_IN_WAIT, phone_asks=devicework.MAX_RUN)
    assert not askform.needs_form(driver, _res(), "implement")
    assert devicework.to_claude(driver, _res())
    assert "crdt-sync/password" in driver.state.extra["nudge"]


@pytest.mark.parametrize(
    "reply",
    [
        "A: phone: plug the Pixel in; phone_ready.json is staged",
        "A: approve the new logo, installed on the phone",
        "A: the Caddy block needs root; see the diff",
    ],
)
def test_other_bare_asks_are_not_phone_work(reply: str) -> None:
    assert not devicework.bare_work(reply)


def test_every_session_hears_that_sign_ins_are_its_own() -> None:
    assert "crdt-sync/password" in standing.GRANT
    assert "recommended answer has kuhy" in standing.GRANT
