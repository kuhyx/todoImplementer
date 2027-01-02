"""The reset watch: one token optimization note per usage reset, started first, never filed twice."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from resetfakes import CARD, T0, WEEK, Watch
from todoimpl.runner import tokenopt
from todoimpl.usage import hold

if TYPE_CHECKING:
    from fake_todo_mcp import FakeTodoMcp
    from servicefakes import Rig


@pytest.fixture
def w(rig: Rig, fake: FakeTodoMcp) -> Watch:
    return Watch(rig, fake)


def test_t2558_a_weekly_reset_files_one_high_note_and_starts_it_first(w: Watch) -> None:
    w.week(T0)
    w.tick()  # a first start only learns the window
    assert w.added() == []
    assert w.state()["week_resets_at"] == T0
    w.now = T0 + 120.0
    w.week(T0 + WEEK)
    w.tick()
    (added,) = w.added()
    key = tokenopt.iso(T0)
    assert (added["repo"], added["priority"]) == (tokenopt.REPO, "high")
    assert added["title"] == f"Token optimization after reset {key[:10]}"
    for step in tokenopt.STEPS:
        assert step in added["body"]
    assert "\ndone: " in added["body"]  # spares the Spec stage: no questions
    assert f"Reset-Key: {key}" in added["body"]
    assert w.starts() == [("start", CARD, True)]
    assert w.sched.extras[0] == {"tokenopt": {"key": key, "at": T0 + 120.0}}
    ((card, line),) = w.lines  # the feed line; the test home has no ~/.claude to make a worktree of
    assert card == CARD
    assert line.startswith(f"token optimization after reset {key[:10]}; ~/.claude worktree: ")
    assert w.state()["last_reset"] == key
    assert w.state()["pending"] is None
    for _ in range(3):
        w.tick()
    assert len(w.added()) == 1


def test_t2558_jitter_in_resets_at_is_no_reset(w: Watch) -> None:
    w.week(T0)
    w.tick()
    w.week(T0 + 0.4)
    w.tick()
    w.week(T0 - 2.0)
    w.tick()
    assert w.added() == []
    assert w.state().get("pending") is None


def test_over_the_days_cap_the_note_is_filed_and_starts_when_the_cap_lifts(w: Watch) -> None:
    w.week(T0)
    w.tick()
    w.now = T0 + 120.0
    w.week(T0 + WEEK, used=0.3)
    hold.observe(w.rig.root, 0.3, T0 + WEEK, w.now)  # day 1 allows less
    w.tick()
    w.tick()
    assert len(w.added()) == 1
    assert w.starts() == []
    w.now = T0 + hold.DAY + 60.0
    w.tick()
    assert w.starts() == [("start", CARD, True)]
