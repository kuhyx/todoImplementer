"""Sessions of the other devices: the push, the mirror, and what the board refuses in them (sessions/devices.py)."""

from __future__ import annotations

import base64
import gzip
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest
from todoimpl import night
from todoimpl.board import sessioncards
from todoimpl.board.state import run_root
from todoimpl.http import device_push
from todoimpl.http import sessions as http_sessions
from todoimpl.http.device_gate import Admission, Gate
from todoimpl.sessions import api, devices, live, lookup, phonestore, phoneturn, remote, sendguard, termsession, where
from todoimpl.sessions.result import MutationResult, to_payload

SID = "11111111-2222-4333-8444-555555555555"
FILE = f"-home-kuchy-src-demo/{SID}.jsonl"


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TODOIMPL_HOME", str(tmp_path / "run"))
    monkeypatch.setattr(api, "SCANNER", api.Scanner())
    monkeypatch.setattr(api, "projects_dir", lambda: tmp_path / "projects")
    monkeypatch.setattr(live, "processes", lambda *_: {})
    monkeypatch.setattr(remote, "SENT", {})
    monkeypatch.setenv("TODOIMPL_SSH_CONFIG", str(tmp_path / "none"))  # no device answers on ssh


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


def _ssh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int = 0, said: str = "") -> list[tuple[list[str], Any]]:
    """Make the laptop an ssh host that answers `said`; return what each ssh got (argv, the request)."""
    (tmp_path / "ssh_config").write_text("Host kuchynet 10.8.0.3\n    User kuchy\n", encoding="utf-8")
    monkeypatch.setenv("TODOIMPL_SSH_CONFIG", str(tmp_path / "ssh_config"))
    calls: list[tuple[list[str], Any]] = []

    def run(argv: list[str], **kw: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append((argv, json.loads(kw["input"])))
        return subprocess.CompletedProcess(argv, code, said.encode(), b"ssh: no route")

    monkeypatch.setattr(where, "panes", dict)  # no tmux call: every run is an ssh
    monkeypatch.setattr(remote.subprocess, "run", run)
    return calls


def test_a_prompt_goes_to_the_laptop_over_ssh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """kuhy, 2026-12-24: "every session on every device should be promptable from todoimplementer"."""
    said = json.dumps(to_payload(MutationResult(ok=True, refused=False, summary="Resumed in ti-s-11111111.")))
    calls = _ssh(tmp_path, monkeypatch, said=f"noise\n{said}\n")
    _push(TALK)
    (card,) = sessioncards.cards()
    assert card["send_reason"] is None
    assert card["open_reason"] is not None  # its window is on the laptop
    assert sendguard.reason(api.scan_all()[SID], sendguard.Context({}, {}, None), None) is None
    png = b"\x89PNG\r\n\x1a\nrest"
    assert phoneturn.send(SID, "go on; rm $HOME", (png,)).ok
    assert termsession.send(SID, "more").summary == "Resumed in ti-s-11111111."
    (argv, first), (_, second) = calls
    assert argv[-2:] == ["kuchynet", remote.COMMAND]  # his text is on stdin, never in a command
    assert first == {
        "id": SID, "text": "go on; rm $HOME", "images": [{"ext": "png", "data_b64": base64.b64encode(png).decode()}],
    }  # fmt: skip
    assert second == {"id": SID, "text": "more", "images": []}


def test_what_the_laptop_refuses_is_shown_and_a_closed_lid_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    busy = "Claude is working in Terminator on the PC: Send takes it over once it stops"
    _ssh(tmp_path, monkeypatch, said=json.dumps(to_payload(MutationResult.refusal(busy, busy))))
    _push(TALK, alive={SID: "busy"})
    refused = phoneturn.send(SID, "go on")
    assert (refused.ok, refused.refused) == (False, True)
    assert refused.summary == busy.replace("the PC", "your laptop kuchynet")
    assert phonestore.load()[SID]["reason"] == refused.summary  # its tile names why
    _ssh(tmp_path, monkeypatch, code=255)
    assert phoneturn.send(SID, "go on").summary == "your laptop kuchynet does not answer: is it on and online?"
    _ssh(tmp_path, monkeypatch, code=1)
    broken = termsession.send(SID, "go on")
    assert (broken.ok, broken.refused, broken.stderr) == (False, False, "ssh: no route")


def test_the_laptop_types_what_the_board_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []
    for name in ("TODOIMPL_SSH_CONFIG", "PATH"):  # `take` sets them: put back after the test
        monkeypatch.setenv(name, "/usr/bin")
    monkeypatch.setattr(remote, "_away_server", lambda: None)
    monkeypatch.setattr(
        termsession, "send", lambda sid, text: sent.append(text) or MutationResult(True, False, "Sent.", session=sid)
    )
    image = {"ext": "png", "data_b64": base64.b64encode(b"\x89PNG\r\n\x1a\nrest").decode()}
    assert remote.take(json.dumps({"id": SID, "text": "look", "images": [image]}).encode()).ok
    text, _, path = sent[0].partition("[Image #1] = ")
    assert text.startswith("look\n\n")
    assert Path(path).read_bytes().endswith(b"rest")
    assert f"{Path.home()}/.local/bin" in os.environ["PATH"]  # an ssh login's has no claude
    assert not remote.take(b"junk").ok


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


def test_the_open_sheet_waits_for_the_laptops_answer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """T2695. The copy here is old right after a send: "no turn runs" ended the app's poll, the answer never showed."""

    def running() -> bool:
        return json.loads(http_sessions.transcript_page(SID, "").body)["running"]

    _ssh(tmp_path, monkeypatch, said=json.dumps(to_payload(MutationResult(ok=True, refused=False, summary="Sent."))))
    _push(TALK)
    assert not running()
    assert termsession.send(SID, "more").ok
    assert running()
    resumed = _line("assistant", "No response requested.", stop_reason="stop_sequence")
    _push(resumed, at=len(TALK))
    assert running()  # the resume's own line is no answer
    answer = _line("assistant", "done", stop_reason="end_turn")
    _push(answer, at=len(TALK) + len(resumed))
    assert not running()
    assert termsession.send(SID, "again").ok
    monkeypatch.setattr(remote, "AWAIT_S", 0)  # a device that went silent is not asked for ever
    assert not running()
