"""A session's status settled by whether its claude still runs (sessions/live.py, kuhy 2026-12-07)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
import sessfix as fx
from sessrunner import FakeRunner
from todoimpl.sessions import api, live
from todoimpl.sessions.live import running as real_running
from todoimpl.sessions.parse import Session, read_session

PARENT = "74c2d9f0-0a53-4b1c-a245-7ec874df1110"
OLD = 1_700_000_000  # an mtime far past FRESH_SECONDS


def _stopped(record: dict[str, Any], reason: str) -> dict[str, Any]:
    record["message"]["stop_reason"] = reason
    return record


def _exchange(last_stop: str, *, prompt_after: bool = False) -> list[dict[str, Any]]:
    """A prompt, a tool call, and a last answer that stopped on `last_stop`."""
    records = [
        fx.user("fix the thing", "2026-12-07T08:00:00.000Z"),
        _stopped(fx.assistant(None, "2026-12-07T08:00:01.000Z"), "tool_use"),
        fx.tool_result("2026-12-07T08:00:01.500Z"),
        _stopped(fx.assistant("Fixed and pushed.", "2026-12-07T08:00:02.000Z"), last_stop),
    ]
    if prompt_after:
        records.append(fx.user("and one more", "2026-12-07T08:00:03.000Z"))
    return records + fx.trailer()


def _old(path: Path) -> Path:
    os.utime(path, (OLD, OLD))
    return path


@pytest.mark.parametrize(
    ("stop", "prompt_after", "ended"),
    [
        ("end_turn", False, True),
        ("tool_use", False, False),
        ("end_turn", True, False),
        ("max_tokens", False, False),
    ],
)
def test_ended_means_the_last_turn_finished(
    sysroot: Path, stop: str, prompt_after: bool, ended: bool
) -> None:
    path = fx.write(fx.projects_dir(sysroot), _exchange(stop, prompt_after=prompt_after))
    session = read_session(path)
    assert session is not None
    assert session.ended is ended


@pytest.mark.parametrize(
    ("tag", "state", "gone_on", "ended", "expected"),
    [
        ("untagged", "busy", False, False, "running"),
        ("untagged", "idle", False, True, "untagged"),
        ("question", "idle", False, True, "question"),
        ("untagged", None, False, True, "done"),
        ("untagged", None, False, False, "abandoned"),
        ("needs_action", None, False, False, "abandoned"),
        ("running", None, False, True, "done"),
        ("done", None, False, False, "done"),
        ("continuing", None, False, False, "continuing"),
        ("untagged", "busy", True, False, "continuing"),
        ("untagged", None, True, False, "continuing"),
    ],
)
def test_status_table(
    sysroot: Path, tag: str, state: str | None, gone_on: bool, ended: bool, expected: str
) -> None:
    del sysroot
    session = _session(tag, ended=ended)
    assert live.status(session, state, gone_on) == expected


def _session(
    tag: str, *, ended: bool, title: str = "t", sid: str = fx.SID, mtime_ns: int = OLD * 10**9
) -> Session:
    return Session(
        id=sid,
        cwd=fx.CWD,
        title=title,
        status=tag,
        last_ts="2026-12-07T08:00:02.000Z",
        last_user="x",
        last_assistant="y",
        mtime_ns=mtime_ns,
        path="/x",
        ended=ended,
    )


def test_settle_copies_and_marks_the_parent_of_a_cont_auto_session_continuing(sysroot: Path) -> None:
    del sysroot
    parent = _session("untagged", ended=False, sid=PARENT)
    child = _session("untagged", ended=False, title=f"cont-auto-{PARENT}")
    sessions = {PARENT: parent, fx.SID: child}
    settled = live.settle(sessions, live={fx.SID: "busy"}, now=OLD + 10**6)
    assert settled[PARENT].status == "continuing"
    assert settled[fx.SID].status == "running"
    assert parent.status == "untagged"  # the scanner's cached copy stays as parsed


def test_a_transcript_written_just_now_counts_as_live(sysroot: Path) -> None:
    del sysroot
    fresh = _session("untagged", ended=False, mtime_ns=OLD * 10**9)
    settled = live.settle({fx.SID: fresh}, live={}, now=OLD + 5)
    assert settled[fx.SID].status == "running"


def _proc(root: Path, pid: int, start: str) -> None:
    (root / str(pid)).mkdir(parents=True)
    fields = ["S", *(str(n) for n in range(4, 22)), start, "0"]
    (root / str(pid) / "stat").write_text(f"{pid} (claude x) {' '.join(fields)}\n", encoding="utf-8")


def test_running_reads_only_live_interactive_claudes(tmp_path: Path) -> None:
    folder, proc = tmp_path / "sessions", tmp_path / "proc"
    folder.mkdir()
    _proc(proc, 10, "555")
    _proc(proc, 11, "777")
    _proc(proc, 12, "888")
    _proc(proc, 15, "999")
    (proc / "15/cmdline").write_bytes(b"claude\0-p\0hi\0--resume\0e\0")
    _proc(proc, 16, "444")
    (proc / "16/cmdline").write_bytes(b"claude\0--resume\0f\0")
    files: dict[str, object] = {
        "10": {"pid": 10, "sessionId": "a", "kind": "interactive", "status": "busy", "procStart": "555"},
        "11": {
            "pid": 11,
            "sessionId": "b",
            "kind": "interactive",
            "status": "idle",
            "procStart": "1",
        },  # pid reused
        "12": {"pid": 12, "sessionId": "c", "kind": "sdk", "status": "busy", "procStart": "888"},
        "13": {
            "pid": 13,
            "sessionId": "d",
            "kind": "interactive",
            "status": "idle",
            "procStart": "9",
        },  # pid gone
        # a `claude -p` turn (board or phone) writes kind interactive too: not a terminal (c519e970-2)
        "15": {
            "pid": 15,
            "sessionId": "e",
            "kind": "interactive",
            "entrypoint": "sdk-cli",
            "procStart": "999",
        },
        # a terminal claude whose env says sdk-cli (opened from a board turn's env) is still one
        "16": {
            "pid": 16,
            "sessionId": "f",
            "kind": "interactive",
            "entrypoint": "sdk-cli",
            "procStart": "444",
        },
    }
    for name, data in files.items():
        (folder / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
    (folder / "14.json").write_text("{not json", encoding="utf-8")
    assert real_running(folder, proc) == {"a": "busy", "f": "idle"}


def test_listing_settles_closed_sessions(sysroot: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live, "running", real_running)
    projects = fx.projects_dir(sysroot)
    _old(fx.write(projects, _exchange("end_turn"), sid=fx.SID))
    _old(fx.write(projects, _exchange("tool_use"), sid=fx.OTHER_SID))
    rows = {r["id"]: r for r in api.listing(FakeRunner({}))["sessions"]}
    assert (rows[fx.SID]["status"], rows[fx.SID]["done"]) == ("done", True)
    assert (rows[fx.OTHER_SID]["status"], rows[fx.OTHER_SID]["done"], rows[fx.OTHER_SID]["group"]) == (
        "abandoned",
        True,
        4,
    )


def test_listing_keeps_a_live_claude_open(sysroot: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live, "running", real_running)
    monkeypatch.setattr(live, "_headless", lambda *_a: False)  # this pid is pytest's: its argv may hold `-p`
    _old(fx.write(fx.projects_dir(sysroot), _exchange("tool_use")))
    stat = Path("/proc/self/stat").read_text(encoding="utf-8")
    start = stat[stat.rfind(")") + 2 :].split()[19]
    folder = sysroot / fx.HOME.lstrip("/") / ".claude/sessions"
    folder.mkdir(parents=True)
    record = {
        "pid": os.getpid(),
        "sessionId": fx.SID,
        "kind": "interactive",
        "status": "busy",
        "procStart": start,
    }
    (folder / f"{os.getpid()}.json").write_text(json.dumps(record), encoding="utf-8")
    (row,) = api.listing(FakeRunner({}))["sessions"]
    assert (row["status"], row["done"]) == ("running", False)
