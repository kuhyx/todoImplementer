"""The one ticket of builds that were slow only because the PC was full (kuhy, 2026-12-24)."""

from __future__ import annotations

from errfakes import rec
from todoimpl.errors import ticket
from todoimpl.errors.record import parse
from todoimpl.runner import heavybuild


def test_the_pc_overloaded_ticket_asks_for_less_load_not_for_a_faster_build() -> None:
    record = parse(rec(kind=heavybuild.OVERLOAD_KIND, message=heavybuild.OVERLOAD, detail="last: kuhyx/demo"))
    assert record is not None
    lines = ticket.body(record).splitlines()
    assert lines[:2] == [ticket.OVERLOAD_GOAL, ticket.OVERLOAD_DONE]
    assert heavybuild.LOG in lines[0]
    assert ticket.SCOPE not in lines
    assert ticket.PERF not in lines
    assert "Detail: last: kuhyx/demo" in lines
