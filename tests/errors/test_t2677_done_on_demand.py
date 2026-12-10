"""T2677: an error ticket's done line asks for an on-demand reproduction, never a wait for production.

a5f05d17-0 (book-guard, perf.slow tk.mainloop) held its live check C5 for "the scheduled 11:00 CET
production session" because the done line said "the error no longer reproduces". Recurrence after the
deploy is settle.reopens' job, so the line now says so, and regoal rewrites the old line on open notes.
"""

from __future__ import annotations

from todoimpl.errors import ticket


def test_t2677_done_line_forbids_waiting_for_a_scheduled_run() -> None:
    assert "on demand" in ticket.DONE
    assert "Never wait for a scheduled or production run" in ticket.DONE
    assert "reopens" in ticket.DONE


def test_t2677_regoal_rewrites_the_old_done_line() -> None:
    note = "\n".join(
        ["### Part x-1: Fix app", "Bring this wait under 1 s.", ticket.OLD_DONE, "Error: perf.slow: w"]
    )
    out = ticket.regoal(note)
    assert out is not None
    assert ticket.OLD_DONE not in out.split("\n")
    assert ticket.DONE in out


def test_t2677_regoal_leaves_a_current_note_alone() -> None:
    assert ticket.regoal("\n".join(["### Part x-1: Fix app", ticket.DONE])) is None
