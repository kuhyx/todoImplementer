"""af6bcade-0: a `goal:` line is a done line, so Start goes for kuhy's "goal: i see ..." notes."""

from __future__ import annotations

from todoimpl.board import precheck

NOTE = (
    "ksiegowosc (books) app make those dates have its own calendar we can sync to\n"
    "![](https://kuhy-cloud.duckdns.org/todo-images/x/1.jpg)\n"
    "goal: i see in google calendar these 3 events that i need to do on 1st january"
)


def test_af6bcade_goal_line_counts_as_done() -> None:
    assert precheck.has_done_line(NOTE)
    assert precheck.has_done_line("- **Goal:** the page shows it")


def test_af6bcade_goal_words_elsewhere_do_not() -> None:
    assert not precheck.has_done_line("goals are nice\nGoalkeeper: Bob")
