"""A session something killed resumes by itself, and its card says so (21b9c44a-0, 2026-12-24: "it did not")."""

from __future__ import annotations

import json
import os
import shutil
import signal
import time
import uuid
from typing import TYPE_CHECKING, Any

import pytest
from todoimpl.board import autorun
from todoimpl.board import state as store
from todoimpl.board.card import current_line
from todoimpl.board.state import RunState
from todoimpl.board.status import Status
from todoimpl.term import capped, deliver, host, inputbox, keys, lastturn, revive, watch

if TYPE_CHECKING:
    from pathlib import Path

CARD = "5fdd2bf6-0"
SID = "9f41ae5b-bf23-472d-a58d-99b1164d1e3b"
DIED = 1_798_108_756.0


class Pane:
    """The card's pane: when its claude died (None: it runs) and each line started in it."""

    def __init__(self) -> None:
        self.died: float | None = DIED
        self.lines: list[str] = []
        self.typed: list[str] = []
        self.ready = False

    def start(self, _card: str, _cwd: Path, _run: Path, line: str) -> None:
        self.lines.append(line)
        self.died = None


@pytest.fixture
def pane(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Pane:
    fake = Pane()
    monkeypatch.setattr(capped, "HANDOFF_DIR", tmp_path / "handoff")  # the real session SID names handed off later
    monkeypatch.setattr(host, "died", lambda _card: fake.died)
    monkeypatch.setattr(host, "alive", lambda _card: fake.died is None)
    monkeypatch.setattr(host, "screen", lambda _card: "")
    monkeypatch.setattr(host, "start", fake.start)
    monkeypatch.setattr(inputbox, "ready", lambda _card: fake.ready)
    monkeypatch.setattr(deliver.shellpane, "clear", lambda _card: False)
    monkeypatch.setattr(deliver.runon, "follow", lambda *_a: None)
    monkeypatch.setattr(keys, "send", lambda _card, text: fake.typed.append(text))
    return fake


def _card(root: Path, records: list[dict[str, Any]], view: dict[str, Any] | None = None, **term: Any) -> Path:
    run_dir = root / CARD
    run_dir.mkdir()
    transcript = run_dir / "t.jsonl"
    transcript.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    os.utime(transcript, (DIED - 60, DIED - 60))
    store.save(run_dir, RunState(CARD, "term", worktree=str(run_dir), extra={"term": view} if view else {}))
    term = {"session_id": SID, "transcript": str(transcript), **term}
    (run_dir / "term.json").write_text(json.dumps(term), encoding="utf-8")
    return run_dir


PROMPT = {"type": "user", "message": {"role": "user", "content": "Make it quantum-safe"}}
REPLY = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Doing both now."}]}}
END = {"type": "system", "subtype": "turn_duration"}


def _watch(root: Path, now: float) -> bool:
    watch.refresh(root, CARD, now, lambda *_a: None)
    return revive.comeback(root, CARD, now, lambda *_a: None)


def _line(run_dir: Path, status_: Status) -> str:
    return current_line(status_, store.load(run_dir), None, time.time())


def test_a_killed_session_says_so_and_carries_on_by_itself(tmp_path: Path, pane: Pane) -> None:
    # A Stop after the prompt, yet a Stop hook had sent it on: it was at work.
    run_dir = _card(tmp_path, [PROMPT, REPLY], prompt_at=DIED - 60, stop_at=DIED - 40, end_reason="other")
    assert not _watch(tmp_path, DIED + 3)
    assert "something killed its session: it resumes by itself at" in _line(run_dir, Status.WORKING)
    assert pane.lines == []
    assert _watch(tmp_path, DIED + 16)
    assert pane.lines[0].startswith(f"claude --resume {SID} ")
    assert "carry on from where you stopped" in pane.lines[0]


def test_an_idle_session_comes_back_idle_one_with_builds_running_is_told(tmp_path: Path, pane: Pane) -> None:
    run_dir = _card(tmp_path, [PROMPT, REPLY, END], {"kind": "finished"}, prompt_at=1.0, stop_at=2.0)
    _watch(tmp_path, DIED + 3)
    assert _watch(tmp_path, DIED + 16)
    assert pane.lines == [f"claude --resume {SID}"]
    shutil.rmtree(run_dir)
    pane.died = DIED
    _card(tmp_path, [PROMPT, REPLY, END], {"kind": "working"}, prompt_at=1.0, stop_at=2.0)
    _watch(tmp_path, DIED + 3)
    assert _watch(tmp_path, DIED + 16)
    assert "carry on" in pane.lines[1]


def _stopped(root: Path, halted: float) -> Path:
    """The overseer stopped the session's turn over the day's cap at `halted`; it last wrote at `DIED - 60`."""
    run_dir = _card(root, [PROMPT, REPLY], {"kind": "working"}, prompt_at=DIED - 900)
    st = store.load(run_dir)
    assert st is not None
    st.extra[autorun.KEY] = {"cap": DIED + 9000.0, "asked": halted - 900, "halted": halted, "said": "Go on."}
    store.save(run_dir, st)
    return run_dir


def _record(run_dir: Path) -> dict[str, Any]:
    st = store.load(run_dir)
    assert st is not None
    return autorun.record(st.extra)


def test_a_turn_the_cap_stopped_stays_stopped_when_its_session_comes_back(tmp_path: Path, pane: Pane) -> None:
    run_dir = _stopped(tmp_path, DIED - 61)
    _watch(tmp_path, DIED + 3)
    assert _watch(tmp_path, DIED + 16)
    assert pane.lines == [f"claude --resume {SID}"]
    wrote = DIED + 20  # the resume itself writes to the transcript: no turn of kuhy's
    assert _record(run_dir)["halted"] == DIED + 16 and _record(run_dir)["said"] == "Go on."
    assert autorun.stopped({autorun.KEY: _record(run_dir)}, wrote)


def test_a_turn_begun_after_the_stop_carries_on_when_its_session_comes_back(tmp_path: Path, pane: Pane) -> None:
    run_dir = _stopped(tmp_path, DIED - 600)
    _watch(tmp_path, DIED + 3)
    assert _watch(tmp_path, DIED + 16)
    assert "carry on" in pane.lines[0]
    assert _record(run_dir)["halted"] == DIED - 600


def test_a_stopped_session_that_was_handed_off_is_judged_afresh(
    tmp_path: Path, pane: Pane, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its continuation starts to work at once: with the marks gone the overseer asks it to stop as well."""
    run_dir = _stopped(tmp_path, DIED - 61)
    monkeypatch.setattr(capped, "handoff", lambda _sid: tmp_path / "auto-x.md")
    _watch(tmp_path, DIED + 3)
    assert _watch(tmp_path, DIED + 16)
    assert len(pane.lines) == 1
    assert [_record(run_dir)[mark] for mark in ("cap", "asked", "halted")] == [None, None, None]


def test_one_he_quit_or_ended_with_done_stays_ended(tmp_path: Path, pane: Pane) -> None:
    run_dir = _card(tmp_path, [PROMPT, REPLY, END], end_reason=revive.QUIT, ended_at=DIED)
    assert not _watch(tmp_path, DIED + 900)
    assert _line(run_dir, Status.FINISHED) == "the session ended: Send resumes it"
    # An older quit is no reason: a start drops `ended_at` and leaves `end_reason`.
    (run_dir / "term.json").write_text(json.dumps({"session_id": SID, "end_reason": revive.QUIT}), encoding="utf-8")
    watch.refresh(tmp_path, CARD, DIED + 900, lambda *_a: None)
    pane.died = None  # Cancel and Done end the tmux session: no dead pane is left
    assert not revive.comeback(tmp_path, CARD, DIED + 901, lambda *_a: None)
    assert pane.lines == []


def test_one_killed_again_and_again_waits_longer_then_for_him(tmp_path: Path, pane: Pane) -> None:
    run_dir = _card(tmp_path, [PROMPT, REPLY])
    now = DIED
    for wait in revive.WAITS:
        pane.died = now
        assert not _watch(tmp_path, now + wait - 1)
        assert _watch(tmp_path, now + wait)
        now += wait + 5
    pane.died = now
    assert not _watch(tmp_path, now + 600)
    assert _line(run_dir, Status.FINISHED) == "something killed its session 4 times in an hour: Send resumes it"
    assert len(pane.lines) == len(revive.WAITS)


def test_a_send_never_gets_lost_around_a_comeback(tmp_path: Path, pane: Pane) -> None:
    run_dir = _card(tmp_path, [PROMPT, REPLY])
    now = time.time()
    pane.died = now - 20
    st = store.load(run_dir)
    assert st is not None
    assert _watch(tmp_path, now)
    deliver.deliver(st, run_dir, CARD, "use the other key")  # its input box is not up yet
    assert pane.typed == []
    assert not deliver.flush(st, run_dir, CARD, now + 1)
    pane.ready = True
    assert deliver.flush(st, run_dir, CARD, now + 5)
    assert pane.typed == ["use the other key"]
    pane.died = now + 6
    deliver.deliver(st, run_dir, CARD, "go on")  # dead again, before the board's turn: his message resumes it
    assert pane.lines[-1] == f"claude --resume {SID} 'go on'"
    assert not _watch(tmp_path, now + 200)


@pytest.mark.skipif(shutil.which("tmux") is None, reason="no tmux")
def test_a_real_pane_ended_by_sigterm_is_a_dead_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".zshrc").write_text("", encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(host, "SOCKET", f"ti-test-{uuid.uuid4().hex[:8]}")
    monkeypatch.setattr(host, "ensure_server", lambda: None)
    try:
        assert host.died("c-0") is None  # no session
        host.start("c-0", tmp_path, tmp_path, "sleep 600")
        assert host.died("c-0") is None
        pid = int(host.run("display-message", "-p", "-t", host.pane("c-0"), "#{pane_pid}").stdout)
        os.kill(pid, signal.SIGKILL)
        deadline = time.monotonic() + 15
        while (at := host.died("c-0")) is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert at is not None
        assert abs(at - time.time()) < 20
        assert not host.alive("c-0")
    finally:
        host.run("kill-server")
    assert lastturn.open_turn(None) is False
