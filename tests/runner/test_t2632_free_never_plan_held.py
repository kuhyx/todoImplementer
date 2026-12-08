"""T2632: a free umbrella's public child never rests on the Claude plan limit: it waits for the free ones.

Live (2026-11-29): 15 children of the no-limit umbrella sat `paused_limit` for about 4.9 days. Free work uses
no Claude limit, so when the free models are out a free child waits a few minutes for them (`paused_retry`,
kind `gateway`) instead of falling to the plan and resting until the weekly limit lifts.

Since T2687 (kuhy, 2026-12-08) no ticket runs on the free models: Sonnet works every automatic task, so a
ticket child marked free before rests on the plan like any other card, and the free models' state is moot.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl.board.state import RunState
from todoimpl.credits import route
from todoimpl.runner import chain, freeok, freeroute, retry
from todoimpl.runner.pipeline import LimitHitError
from todoimpl.umbrella import rest

if TYPE_CHECKING:
    from pathlib import Path

RED = "Fix alpha: nolimit.red\nError: nolimit.red: red\nError-Signature: todoimplementer:nolimit-0a1b2c3d4e"
WEEK = 420_000.0


@pytest.fixture(autouse=True)
def _plan_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hold the plan limit for days, make the repo public and the free models out."""
    monkeypatch.setattr(freeok, "public", lambda _repo: True)
    monkeypatch.setattr(freeok, "gateway_up", lambda: False)
    monkeypatch.setattr(route, "choose", lambda _root, _now: route.Choice(None, WEEK))
    monkeypatch.setattr(route, "claim", lambda _root, _now, _card: route.Choice(None, WEEK))


def _child(stage: str = "implement", *, marked: bool = True) -> RunState:
    extra = {freeroute.FREE_FIRST: True} if marked else {}
    return RunState(task_id="umbr0001-1", stage=stage, repo="kuhyx/alpha", note_body=RED, extra=extra)


def test_t2687_a_marked_ticket_child_rests_on_the_plan_like_any_card(tmp_path: Path) -> None:
    st = _child()
    assert not chain.free_child(st)
    assert chain.choose(tmp_path, 100.0, st) == route.Choice(None, WEEK)
    assert chain.claim(tmp_path, 100.0, st.task_id, st) == route.Choice(None, WEEK)
    assert chain.free_wait(st, WEEK) is None


def test_t2632_any_other_card_still_rests_on_the_plan(tmp_path: Path) -> None:
    st = _child(marked=False)
    assert chain.choose(tmp_path, 100.0, st) == route.Choice(None, WEEK)
    assert chain.free_wait(st, WEEK) is None


def test_t2687_an_umbrella_rests_on_the_plan_for_a_child_held_before() -> None:
    for name, marked in (("a-1", True), ("a-2", False)):
        old = _child("paused_limit", marked=marked)
        old.resume_at = WEEK
        with pytest.raises(LimitHitError):
            rest.pause({name: old}, 100.0)


def test_t2687_a_held_ticket_child_waits_for_the_plan_not_the_free_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _child("paused_limit")
    old.resume_at = WEEK
    assert rest.waits(tmp_path, 100.0, old, noted=False)
    monkeypatch.setattr(freeok, "gateway_up", lambda: True)
    assert rest.waits(tmp_path, 100.0, old, noted=False)  # the free models answering changes nothing


def test_t2687_a_direct_ticket_child_is_not_free_either(tmp_path: Path) -> None:
    st = _child(marked=False)  # live: dufs-cloud's first check found no harness, so no `free_first` mark
    st.extra["verdict"] = {"kind": freeroute.DIRECT, "detail": ""}
    assert not chain.free_child(st)
    assert chain.choose(tmp_path, 100.0, st) == route.Choice(None, WEEK)
