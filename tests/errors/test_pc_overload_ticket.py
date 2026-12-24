"""The one ticket of builds that were slow only because the PC was full (kuhy, 2026-12-24)."""

from __future__ import annotations

from pathlib import Path

from errfakes import rec, write_report
from todoimpl.errors import overload, sources, ticket
from todoimpl.errors.record import parse
from todoimpl.runner import heavybuild


def test_the_pc_overloaded_ticket_asks_for_less_load_not_for_a_faster_build() -> None:
    record = parse(rec(kind=overload.KIND, message=overload.MESSAGE, detail="last: kuhyx/demo"))
    assert record is not None
    lines = ticket.body(record).splitlines()
    assert lines[:2] == [ticket.OVERLOAD_GOAL, ticket.OVERLOAD_DONE]
    assert heavybuild.LOG in lines[0]
    assert ticket.SCOPE not in lines
    assert ticket.PERF not in lines
    assert "Detail: last: kuhyx/demo" in lines


def test_an_apps_freezes_count_in_the_same_ticket_as_the_builds(tmp_path: Path) -> None:
    builds = rec(app=overload.APP, repo=overload.BOARD, signature=overload.SIGNATURE, kind=overload.KIND, count=2,
                 message=overload.MESSAGE, detail="last: kuhyx/demo", first_seen="2026-12-24T09:52:03+00:00",
                 last_seen="2026-12-24T09:52:03+00:00", build=0)  # fmt: skip
    slow = rec(app="demo", repo="kuhyx/demo", kind="perf.heavybuild", signature="heavy-flutter-build")
    freeze = rec(app="diet-guard-gate", repo="kuhyx/diet-guard", signature=overload.SIGNATURE, kind=overload.KIND,
                 count=3, detail="the window froze for 6000 ms", first_seen="2026-12-24T07:45:57.294Z",
                 last_seen="2026-12-24T10:00:00.000Z", build=0)  # fmt: skip
    files = [write_report(tmp_path / "a.json", builds, slow), write_report(tmp_path / "b.json", freeze)]
    found = sources.records([sources.Source(f.stem, "", "contract", f) for f in files])
    assert [record.key for _source, record in found] == ["demo:heavy-flutter-build", "todoimplementer:pc-overloaded"]
    one = found[1][1]
    assert (one.count, one.repo, one.open) == (5, overload.BOARD, True)
    assert (one.first_seen, one.last_seen) == ("2026-12-24T07:45:57.294Z", "2026-12-24T10:00:00.000Z")
    assert one.detail == "last: diet-guard-gate, the window froze for 6000 ms"


def test_an_error_the_ingest_never_had_has_nothing_to_close(tmp_path: Path) -> None:
    hook = tmp_path / "app-errors"
    hook.write_text('#!/bin/sh\necho "app-errors: $1" >&2\nexit 1\n')
    hook.chmod(0o755)
    source = sources.Source("demo", "", "contract", tmp_path / "demo.json", (str(hook), "{signature}"))
    assert sources.resolve(source, "unknown error demo heavy-flutter-build")
    assert not sources.resolve(source, "the state cannot be read")
