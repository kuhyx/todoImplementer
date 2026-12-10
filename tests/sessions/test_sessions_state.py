"""The state of a manual session outside it: a job, a unit, CI of a pushed commit and tool errors, no model."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
import sessfix as fx
import statefix as sf
from sessrunner import ok
from todoimpl.sessions import api
from todoimpl.sessions.commands import CommandResult
from todoimpl.sessions.state import StateCache

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch: pytest.MonkeyPatch) -> StateCache:
    cache = StateCache()
    cache.held = set  # no process holds any file open
    monkeypatch.setattr(api, "STATE", cache)
    return cache


def _box(show: str | None = None, runs: str | None = None) -> sf.Box:
    table: dict[tuple[str, ...], CommandResult] = {}
    if show is not None:
        table[sf.SHOW_ARGV] = ok(sf.SHOW_ARGV, show)
    if runs is not None:
        table[sf.RUN_ARGV] = ok(sf.RUN_ARGV, runs)
    return sf.Box(table)


def _entry(box: sf.Box) -> dict[str, Any]:
    payload = api.state_listing(box)
    assert list(payload["state"]) == [fx.SID]
    return payload["state"][fx.SID]


def test_a_job_a_push_and_three_errors_show_with_their_states(sysroot: Path) -> None:
    fx.write(fx.projects_dir(sysroot), sf.records())
    entry = _entry(_box(sf.show(), sf.runs("completed", "success")))
    (job,) = entry["jobs"]
    assert (job["id"], job["state"], job["command"]) == ("bjob1", "stopped", "make test > /tmp/out.log")
    assert entry["units"] == [{"name": sf.UNIT, "state": "running"}]
    (ci,) = entry["ci"]
    assert (ci["sha"], ci["repo"], ci["state"]) == (sf.FULL, sf.REPO, "success")
    assert ci["runs"][0]["conclusion"] == "success"
    assert [(e["kind"], e["tool"]) for e in entry["errors"]] == [
        ("billing", "Bash"),
        ("permission", "Bash"),
        ("archived", "Bash"),
    ]
    assert "Credit balance is too low" in entry["errors"][0]["text"]
    assert (entry["running"], entry["ci_state"], entry["error_count"]) == (1, "success", 3)


def test_a_failed_run_is_failure_and_a_pending_one_is_asked_again(sysroot: Path) -> None:
    fx.write(fx.projects_dir(sysroot), sf.records())
    box = _box(sf.show(), sf.runs("in_progress", ""))
    assert _entry(box)["ci_state"] == "pending"
    box.responses[sf.RUN_ARGV] = ok(sf.RUN_ARGV, sf.runs("completed", "failure"))
    assert _entry(box)["ci_state"] == "failure"


def test_a_job_with_a_notification_is_done_and_a_held_output_file_is_running(
    sysroot: Path, fresh_state: StateCache
) -> None:
    fx.write(fx.projects_dir(sysroot), sf.records(notified=True))
    assert _entry(_box(sf.show(), sf.runs()))["jobs"][0]["state"] == "done"
    fx.write(fx.projects_dir(sysroot), sf.records())
    fresh_state.held = lambda: {"/tmp/jobs/bjob1.output"}
    assert _entry(_box(sf.show(), sf.runs()))["jobs"][0]["state"] == "running"


def test_an_error_a_later_call_fixed_is_not_listed(sysroot: Path) -> None:
    fx.write(fx.projects_dir(sysroot), sf.records(retried=True))
    assert [e["kind"] for e in _entry(_box(sf.show(), sf.runs()))["errors"]] == ["billing", "permission"]


def test_a_second_load_asks_nothing_finished_again(sysroot: Path, fresh_state: StateCache) -> None:
    fx.write(fx.projects_dir(sysroot), sf.records())
    box = _box(sf.show("inactive", "dead"), sf.runs())
    first = api.state_listing(box)
    assert first["probes"] > 0
    assert first["state"][fx.SID]["units"][0]["state"] == "stopped"
    box.calls.clear()
    second = api.state_listing(box)
    assert second["probes"] == 0
    assert box.calls == []
    assert second["read_bytes"] == first["read_bytes"]  # the transcript was not read again
    assert second["state"] == first["state"]


def test_a_stopped_unit_changes_from_running_on_the_next_load(sysroot: Path) -> None:
    fx.write(fx.projects_dir(sysroot), sf.records())
    box = _box(sf.show(), sf.runs())
    assert _entry(box)["units"][0]["state"] == "running"
    box.responses[sf.SHOW_ARGV] = ok(sf.SHOW_ARGV, sf.show("inactive", "dead"))
    assert _entry(box)["units"][0]["state"] == "stopped"


def test_only_appended_bytes_are_read(sysroot: Path, fresh_state: StateCache) -> None:
    path = fx.write(fx.projects_dir(sysroot), sf.records())
    box = _box(sf.show(), sf.runs())
    api.state_listing(box)
    first = fresh_state.reader.bytes_read
    extra = sf.records(notified=True)[-4]  # the notification record only
    with path.open("a", encoding="utf-8") as handle:
        import json  # noqa: PLC0415

        handle.write(json.dumps(extra) + "\n")
    entry = _entry(box)
    assert entry["jobs"][0]["state"] == "done"
    assert 0 < fresh_state.reader.bytes_read - first < len(json.dumps(extra)) + 2


def test_failing_probes_are_unknown_never_an_error(sysroot: Path) -> None:
    fx.write(fx.projects_dir(sysroot), sf.records())
    entry = _entry(sf.Box({}))  # systemctl and gh both answer non-zero
    assert entry["units"][0]["state"] == "unknown"
    assert entry["ci"][0]["state"] == "unknown"
    assert entry["error_count"] == 3  # what the transcript says does not need a probe


def test_done_and_old_sessions_are_left_out(sysroot: Path) -> None:
    import os  # noqa: PLC0415

    records = sf.records()[:-4] + [fx.assistant("D: finished", "2026-12-01T08:06:00.000Z"), *fx.trailer()]
    path = fx.write(fx.projects_dir(sysroot), records)
    assert api.state_listing(_box(sf.show(), sf.runs()))["state"] == {}
    fx.write(fx.projects_dir(sysroot), sf.records())
    os.utime(path, (1_700_000_000, 1_700_000_000))
    assert api.state_listing(_box(sf.show(), sf.runs()))["state"] == {}
