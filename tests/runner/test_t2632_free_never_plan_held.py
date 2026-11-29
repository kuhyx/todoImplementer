"""T2632: a free umbrella's public child never rests on the Claude plan limit: it waits for the free ones.

Live (2026-11-29): 15 children of the no-limit umbrella sat `paused_limit` for about 4.9 days. Free work uses
no Claude limit, so when the free models are out a free child waits a few minutes for them (`paused_retry`,
kind `gateway`) instead of falling to the plan and resting until the weekly limit lifts.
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


def test_t2632_a_free_child_waits_minutes_for_the_free_models_not_days_for_the_plan(tmp_path: Path) -> None:
    st = _child()
    assert chain.choose(tmp_path, 100.0, st) == route.Choice(None, 100.0 + chain.FREE_WAIT)
    assert chain.claim(tmp_path, 100.0, st.task_id, st) == route.Choice(None, 100.0 + chain.FREE_WAIT)
    wait = chain.free_wait(st, 100.0 + chain.FREE_WAIT)
    assert isinstance(wait, retry.RetryLaterError)
    assert (wait.until, wait.kind) == (100.0 + chain.FREE_WAIT, "gateway")


def test_t2632_any_other_card_still_rests_on_the_plan(tmp_path: Path) -> None:
    st = _child(marked=False)
    assert chain.choose(tmp_path, 100.0, st) == route.Choice(None, WEEK)
    assert chain.free_wait(st, WEEK) is None


def test_t2632_an_umbrella_never_rests_days_on_a_free_child_held_before_the_fix() -> None:
    old = _child("paused_limit")
    old.resume_at = WEEK
    with pytest.raises(retry.RetryLaterError) as hit:
        rest.pause({"a-1": old}, 100.0)
    assert (hit.value.until, hit.value.kind) == (100.0 + chain.FREE_WAIT, "gateway")
    private = _child("paused_limit", marked=False)
    private.resume_at = WEEK
    with pytest.raises(LimitHitError):
        rest.pause({"a-2": private}, 100.0)


def test_t2632_a_held_free_child_goes_on_once_the_free_models_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _child("paused_limit")
    assert rest.waits(tmp_path, 100.0, old, noted=False)
    monkeypatch.setattr(freeok, "gateway_up", lambda: True)
    assert not rest.waits(tmp_path, 100.0, old, noted=False)


def test_t2632_a_direct_child_checked_while_the_harness_was_out_counts_as_free(tmp_path: Path) -> None:
    st = _child(marked=False)  # live: dufs-cloud's first check found no harness, so no `free_first` mark
    st.extra["verdict"] = {"kind": freeroute.DIRECT, "detail": ""}
    assert chain.free_child(st)
    assert chain.choose(tmp_path, 100.0, st) == route.Choice(None, 100.0 + chain.FREE_WAIT)
