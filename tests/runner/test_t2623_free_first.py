"""T2623, T2687: a `Tier: free` umbrella's public child took the free route even while the plan could run it.

Since T2687 (kuhy, 2026-12-08: automatic tasks "should ALWAYS be done by CLAUDE SONNET") a ticket never goes on
the free models: an old child still marked `free_first` runs on the plan, and a down gateway changes nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl.board.state import RunState
from todoimpl.credits import route
from todoimpl.runner import chain, freeok, freeroute

if TYPE_CHECKING:
    from pathlib import Path

RED = "Fix alpha: nolimit.red\nError: nolimit.red: red\nError-Signature: todoimplementer:nolimit-0a1b2c3d4e"


@pytest.fixture(autouse=True)
def _plan_free(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The plan has room (a claim would count a turn), the repo is public, the gateway up."""
    claimed: list[str] = []
    monkeypatch.setattr(freeok, "public", lambda _repo: True)
    monkeypatch.setattr(freeok, "gateway_up", lambda: True)
    monkeypatch.setattr(route, "choose", lambda _root, _now: route.Choice("plan"))

    def claim(_root: Path, _now: float, card: str) -> route.Choice:
        claimed.append(card)
        return route.Choice("plan")

    monkeypatch.setattr(route, "claim", claim)
    return claimed


def _child(body: str = RED, **extra: object) -> RunState:
    return RunState(task_id="umbr0001-1", stage="implement", repo="kuhyx/alpha", note_body=body, extra=extra)


def test_t2687_a_free_first_ticket_child_runs_on_the_plan(tmp_path: Path, _plan_free: list[str]) -> None:
    st = _child(**{freeroute.FREE_FIRST: True})
    assert not chain.free_child(st)
    assert chain.choose(tmp_path, 0.0, st).route == "plan"
    assert chain.claim(tmp_path, 0.0, st.task_id, st).route == "plan"
    assert _plan_free == [st.task_id]


def test_t2623_without_the_mark_the_plan_runs_it(tmp_path: Path) -> None:
    assert chain.choose(tmp_path, 0.0, _child()).route == "plan"


def test_t2623_an_app_error_never_goes_free_even_marked(tmp_path: Path) -> None:
    st = _child("Error-Signature: kartka:02b0d43d9f", **{freeroute.FREE_FIRST: True})
    assert chain.choose(tmp_path, 0.0, st).route == "plan"


def test_t2687_a_down_gateway_never_holds_a_ticket_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(freeok, "gateway_up", lambda: False)  # T2632 waited for the free models; T2687: no
    choice = chain.choose(tmp_path, 0.0, _child(**{freeroute.FREE_FIRST: True}))
    assert choice.route == "plan"
