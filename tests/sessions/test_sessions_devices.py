"""Sessions of the other devices: the push, the mirror, and what the board refuses in them (sessions/devices.py)."""

from __future__ import annotations

import gzip
import json
import time
from typing import TYPE_CHECKING, Any

import pytest
from todoimpl import night
from todoimpl.board import sessioncards
from todoimpl.board.state import run_root
from todoimpl.http import device_push
from todoimpl.http.device_gate import Admission, Gate
from todoimpl.sessions import api, devices, live, lookup, termsession
from todoimpl.sessions.result import MutationResult

if TYPE_CHECKING:
    from pathlib import Path

SID = "11111111-2222-4333-8444-555555555555"
FILE = f"-home-kuchy-src-demo/{SID}.jsonl"


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TODOIMPL_HOME", str(tmp_path / "run"))
    monkeypatch.setattr(api, "SCANNER", api.Scanner())
    monkeypatch.setattr(api, "projects_dir", lambda: tmp_path / "projects")
    monkeypatch.setattr(live, "processes", lambda *_: {})


def _line(kind: str, text: str, **message: Any) -> bytes:
    content: Any = text if kind == "user" else [{"type": "text", "text": text}]
    record = {
        "parentUuid": None,
        "type": kind,
        "cwd": "/home/kuchy/src/demo",
        "timestamp": "2026-12-24T10:00:00.000Z",
        "message": {"role": kind, "content": content, **message},
    }
    return json.dumps(record, separators=(",", ":")).encode() + b"\n"


TALK = _line("user", "fix the login") + _line("assistant", "Fixed.", stop_reason="end_turn", model="claude-opus-5-6")


def _push(data: bytes, at: int = 0, alive: dict[str, str] | None = None, **more: Any) -> dict[str, Any]:
    item = {"path": FILE, "at": at, "size": len(data), "mtime": time.time_ns(), **more.pop("item", {})}
    head = {"device": "laptop-kuchynet", "live": alive or {}, "files": [item], **more}
    return devices.push(gzip.compress(json.dumps(head).encode() + b"\n" + data))


def test_a_pushed_session_is_a_card_that_names_its_device() -> None:
    assert _push(TALK, alive={SID: "busy"}) == {"have": {FILE: len(TALK)}}
    (card,) = sessioncards.cards()
    assert (card["id"], card["title"], card["device"]) == (SID, "fix the login", "laptop kuchynet")
    assert card["kind"] == "working"
    assert card["send_reason"] == card["open_reason"] == "it is on your laptop kuchynet: go on there"


def test_only_bytes_that_continue_the_mirror_are_taken() -> None:
    half = len(TALK) // 2
    _push(TALK[:half])
    assert _push(TALK[half:], at=half + 5)["have"][FILE] == half  # a gap: told where to go on
    assert _push(TALK[half:], at=half)["have"][FILE] == len(TALK)
    assert (devices.root() / "laptop-kuchynet" / "projects" / FILE).read_bytes() == TALK
    assert _push(b"new\n", item={"reset": True})["have"][FILE] == 4  # the transcript was rewritten


def test_a_silent_device_is_idle_after_two_hours_and_forgotten_after_a_day() -> None:
    _push(TALK, alive={SID: "busy"})
    now = time.time()
    assert devices.elsewhere(now) == {SID: "busy"}
    assert devices.elsewhere(now + devices.BUSY_SECONDS + 1) == {SID: "idle"}
    assert devices.elsewhere(now + devices.LIVE_SECONDS + 1) == {}


@pytest.mark.parametrize(
    "change",
    [
        {"device": "../x"},
        {"live": {SID: "dancing"}},
        {"item": {"path": f"../../{SID}.jsonl"}},
        {"item": {"path": f"a/{SID}.json"}},
        {"item": {"size": 3}},
        {"item": {"at": -1}},
    ],
)
def test_a_bad_push_stores_nothing(change: dict[str, Any]) -> None:
    with pytest.raises(devices.PushError):
        _push(TALK, **change)
    assert not run_root().joinpath("devices").exists()


def test_the_board_does_not_resume_or_delete_it_but_marks_it_done() -> None:
    _push(TALK)
    refused = lookup.here({"id": SID})
    assert isinstance(refused, MutationResult)
    assert "laptop kuchynet" in refused.summary
    assert not termsession.send(SID, "go on").ok
    assert termsession.done(SID).ok


def test_the_route_wants_its_own_key_and_works_at_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TODOIMPL_PUSH_KEY", str(tmp_path / "push.key"))
    monkeypatch.setattr(night, "is_night", lambda: True)
    gate = Gate.create(8786)
    assert isinstance(gate.admit("POST", device_push.PATH, ["agents.example"], []), Admission)
    assert not isinstance(gate.admit("POST", "/api/board", ["agents.example"], []), Admission)
    assert not isinstance(gate.admit("GET", device_push.PATH, ["agents.example"], []), Admission)

    body = gzip.compress(json.dumps({"device": "phone", "live": {}, "files": []}).encode() + b"\n")
    headers = {"Content-Length": str(len(body)), device_push.KEY_HEADER: "secret"}
    assert device_push.handle(headers, lambda _: body).status == 403  # no key file yet: nobody may push
    (tmp_path / "push.key").write_text("secret\n", encoding="utf-8")
    assert device_push.handle(headers, lambda _: body).status == 200
    assert device_push.handle(headers | {device_push.KEY_HEADER: "other"}, lambda _: body).status == 403
    assert device_push.handle(headers, lambda _: b"junk").status == 400
