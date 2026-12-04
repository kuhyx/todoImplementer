"""T2655: a stall ticket's goal is the 60 s its message names, not an app wait's 1 s (21b9c44a-0)."""

from __future__ import annotations

from errfakes import rec
from todoimpl.errors import ticket
from todoimpl.errors.record import AppError, parse
from todoimpl.stall.report import MESSAGE


def _record(**over: object) -> AppError:
    found = parse(rec(**over))
    assert found is not None
    return found


STALL = MESSAGE.format(cause="job-python3")


def test_t2655_a_stall_ticket_says_60_s() -> None:
    lines = ticket.body(_record(kind="perf.stall", message=STALL)).splitlines()
    assert lines[0] == ticket.WAIT.format(limit=60)


def test_t2655_regoal_lifts_an_open_stall_ticket_from_1_s_to_60_s() -> None:
    goal = f"{ticket.WAIT_GOAL}\n{ticket.DONE}\n{ticket.PERF}"
    block = f"{goal}\n\nError: perf.stall: {STALL}\nError-Signature: s:st"
    text = ticket.regoal(block)
    assert text is not None
    assert text.splitlines()[0] == ticket.WAIT.format(limit=60)
    assert ticket.regoal(text) is None


def test_t2655_an_app_wait_keeps_1_s() -> None:
    lines = ticket.body(_record(kind="perf.slow", message="the library took 2.4 s to show")).splitlines()
    assert lines[0] == ticket.WAIT_GOAL
