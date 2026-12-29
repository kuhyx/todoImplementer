"""A phone or page turn in a session: the guard's reasons and order, the store, send, new and stop (c519e970-2)."""

from __future__ import annotations

import dataclasses
import json
from typing import TYPE_CHECKING, Any

import pytest
import sessfix as fx
from todoimpl.runner import launch, orphans
from todoimpl.sessions import live, phonestore, phoneturn, sendguard, where
from todoimpl.sessions.parse import Session
from todoimpl.term import asking, keys

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A sandbox run root, no live claude (none in a board pane) and an open allowance gate."""
    root = tmp_path / "board"
    root.mkdir()
    monkeypatch.setenv("TODOIMPL_HOME", str(root))
    monkeypatch.setattr(live, "running", lambda *_a: {})
    monkeypatch.setattr(sendguard, "gate", lambda *_a: None)
    monkeypatch.setattr(sendguard, "places", lambda *_a: {})
    return root


def _session(sysroot: Path, cwd: str = fx.CWD) -> Session:
    (sysroot / cwd.lstrip("/")).mkdir(parents=True, exist_ok=True)
    return Session(fx.SID, cwd, "fix the thing", "done", None, "", "", 0, "", model="claude-opus-5-5")


def _row(state: str = phonestore.RUNNING, **extra: Any) -> dict[str, Any]:
    return {"state": state, "started": 1.0, "run_dir": "", "stem": "s", "seen": False, **extra}


def _ctx(
    live_ids: dict[str, str] | None = None,
    rows: dict[str, Any] | None = None,
    gate: str | None = None,
    places: dict[str, where.Place] | None = None,
):
    return sendguard.Context(live_ids or {}, rows or {}, gate, places or {})


TERMINATOR = "it runs in Terminator on the PC: type there"
PANE = where.Place("tmux", "ti-1a0b134a-0")  # a card's session, as in kuhy's screenshot (2026-12-14)


def test_the_guard_names_each_refusal_in_order(sysroot: Path) -> None:
    session = _session(sysroot)
    own = {fx.SID: _row()}
    # its own turn first: a headless turn's claude must never read as a terminal
    assert sendguard.reason(session, _ctx({fx.SID: "busy"}, own), None) == sendguard.RUNNING
    terminator = {fx.SID: where.Place("Terminator")}
    assert sendguard.reason(session, _ctx({fx.SID: "idle"}, places=terminator), None) == TERMINATOR
    assert sendguard.reason(session, _ctx({fx.SID: "idle"}), None) == "it runs in a terminal on the PC: type there"
    gone = Session(fx.SID, "/home/tester/src/gone", "t", "done", None, "", "", 0, "")
    assert sendguard.reason(gone, _ctx(), None) == "its folder /home/tester/src/gone no longer exists"
    assert sendguard.reason(session, _ctx(), "the next part") == "it went on in the next part"
    three = {f"x{i}": _row() for i in range(3)}
    assert sendguard.reason(session, _ctx(rows=three), None) == "3 phone turns already running"
    assert sendguard.reason(session, _ctx(gate="over today's allowance until Mon 08:00"), None) == (
        "over today's allowance until Mon 08:00"
    )
    assert sendguard.reason(session, _ctx(rows={fx.SID: _row(phonestore.ENDED)}), None) is None


def test_a_claude_in_a_board_pane_takes_a_send_whatever_holds_a_new_turn(sysroot: Path) -> None:
    """Typing into a pane starts no turn: the cap, the plan limit and a continuation do not hold it."""
    session = _session(sysroot)
    three = {f"x{i}": _row() for i in range(3)}
    busy = _ctx({fx.SID: "busy"}, three, "the plan limit holds turns until Mon 08:00", {fx.SID: PANE})
    assert sendguard.reason(session, busy, "the next part") is None
    assert busy.pane(fx.SID) == "1a0b134a-0"
    assert _ctx(places={fx.SID: PANE}).pane(fx.SID) is None  # its claude quit: a turn resumes it
    assert _ctx({fx.SID: "idle"}, places={fx.SID: where.Place("Terminator")}).pane(fx.SID) is None


def _exit(run_dir: Path, stem: str, code: int, result: dict[str, Any] | None) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / f"{stem}.exit.json").write_text(json.dumps({"code": code, "ended": 50.0}), encoding="utf-8")
    if result is not None:
        (run_dir / f"{stem}.stream.jsonl").write_text(
            json.dumps({"type": "result", **result}) + "\n", "utf-8"
        )


def test_settle_tells_ended_from_failed_and_waits_until_seen(home: Path) -> None:
    _exit(home / "sess-a", "ok", 0, {"is_error": False, "result": "pong"})
    _exit(home / "sess-b", "bad", 1, {"is_error": True, "result": "Prompt is too long"})
    phonestore.put("a", _row(run_dir=str(home / "sess-a"), stem="ok"))
    phonestore.put("b", _row(run_dir=str(home / "sess-b"), stem="bad"))
    rows = phonestore.settle(now=100.0)
    assert (rows["a"]["state"], rows["a"]["ended"]) == (phonestore.ENDED, 50.0)
    assert (rows["b"]["state"], rows["b"]["reason"]) == (phonestore.FAILED, "Prompt is too long")
    assert phonestore.waiting(rows["a"])
    phonestore.mark_seen(("a",))
    assert not phonestore.waiting(phonestore.load()["a"])
    assert phonestore.turn(rows["b"])["state"] == "failed"


def test_a_turn_still_in_its_grace_runs(home: Path) -> None:
    phonestore.put("a", _row(run_dir=str(home / "sess-a"), stem="s", started=99.0))
    assert phonestore.settle(now=100.0)["a"]["state"] == phonestore.RUNNING


class _Launches:
    def __init__(self) -> None:
        self.calls: list[tuple[Path, str, Any]] = []
        self.stopped: list[str] = []

    def start(self, run_dir: Path, stem: str, role: str, inv: Any) -> orphans.Record:
        self.calls.append((run_dir, stem, inv))
        assert role == "session"
        return orphans.Record(stem=stem, role=role, unit=f"unit-{stem}")


@pytest.fixture
def launches(monkeypatch: pytest.MonkeyPatch) -> _Launches:
    fake = _Launches()
    monkeypatch.setattr(launch, "start", fake.start)
    monkeypatch.setattr(launch.Handle, "stop", lambda self, grace=3.0: fake.stopped.append(self.stem))
    monkeypatch.setattr(phonestore, "_outcome", lambda *_a: None)  # every launched turn keeps running
    return fake


def test_send_resumes_on_the_last_model_then_refuses_a_second(sysroot: Path, launches: _Launches) -> None:
    (sysroot / fx.CWD.lstrip("/")).mkdir(parents=True)
    fx.write(fx.projects_dir(sysroot), fx.session("DONE: ok"))
    first = phoneturn.send(fx.SID, "now say ping")
    assert first.ok, first.summary
    (_, _, inv) = launches.calls[0]
    assert inv.argv[inv.argv.index("--resume") + 1] == fx.SID
    assert inv.argv[2] == "now say ping"
    assert "--system-prompt" not in inv.argv
    assert str(inv.cwd).endswith("src/demo")
    assert phonestore.load()[fx.SID]["state"] == phonestore.RUNNING
    second = phoneturn.send(fx.SID, "again")
    assert (second.ok, second.refused, second.summary) == (False, True, sendguard.RUNNING)
    assert len(launches.calls) == 1
    assert phoneturn.stop(fx.SID).ok
    assert launches.stopped and phonestore.load()[fx.SID]["state"] == phonestore.STOPPED
    assert phoneturn.send(fx.SID, "after the stop").ok


def test_new_starts_in_the_repos_checkout_and_the_fourth_is_capped(
    sysroot: Path, launches: _Launches, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    del sysroot
    src = tmp_path / "src"
    (src / "demo").mkdir(parents=True)
    monkeypatch.setattr(phoneturn, "src_root", lambda: src)
    for _ in range(3):
        assert phoneturn.new("kuhyx/demo", "claude-sonnet-5-5", "go").ok
    (_, _, inv) = launches.calls[0]
    assert "--session-id" in inv.argv
    assert inv.argv[inv.argv.index("--model") + 1] == "claude-sonnet-5-6"  # the newest Sonnet (modelfeed.cli)
    assert inv.cwd == src / "demo"
    fourth = phoneturn.new("kuhyx/demo", "claude-sonnet-5-5", "go")
    assert (fourth.refused, fourth.summary) == (True, "3 phone turns already running")
    missing = phoneturn.new("kuhyx/nope", "claude-sonnet-5-5", "go")
    assert missing.refused and "no checkout" in missing.summary


def test_stop_refuses_a_session_with_no_turn() -> None:
    result = phoneturn.stop(fx.SID)
    assert (result.ok, result.refused) == (False, True)


def test_the_gate_ignores_board_holds_and_gives_the_plan_limit_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from todoimpl.credits import route  # noqa: PLC0415
    from todoimpl.usage import hold, limits  # noqa: PLC0415

    monkeypatch.undo()  # the real gate, not the fixture's open one
    real_gate = sendguard.gate
    monkeypatch.setattr(hold, "held", lambda *_a, **_k: True)  # a board hold never stops kuhy's own session
    monkeypatch.setattr(hold, "level", lambda *_a: hold.ALL)
    monkeypatch.setattr(route, "choose", lambda *_a: route.Choice(None, None))
    monkeypatch.setattr(sendguard, "limit_state", lambda *_a: limits.LimitState(None))
    assert real_gate(tmp_path, 1.0) == "the plan limit holds turns until it lifts"
    monkeypatch.setattr(route, "choose", lambda *_a: route.Choice("plan"))
    assert real_gate(tmp_path, 1.0) is None


def test_a_stopped_turn_is_not_running_while_its_transcript_is_fresh() -> None:
    """Stop kills claude mid tool call; a fresh transcript alone no longer reads busy (c519e970-2, C16)."""
    from todoimpl.sessions import api  # noqa: PLC0415 - the listing's overlay, by itself

    cut = Session(fx.SID, fx.CWD, "t", "running", None, "", "", int(100e9), "", ended=False)
    stopped = {fx.SID: _row(phonestore.STOPPED, ended=99.0, seen=True)}
    assert api._with_turns({fx.SID: cut}, stopped, {})[fx.SID].status == live.ABANDONED
    waiting = {fx.SID: _row(phonestore.ENDED, ended=99.0)}
    assert api._with_turns({fx.SID: cut}, waiting, {})[fx.SID].status == "untagged"
    resumed = dataclasses.replace(cut, mtime_ns=int(200e9))  # written to again since: a claude has it
    assert api._with_turns({fx.SID: resumed}, stopped, {})[fx.SID].status == "running"
    assert api._with_turns({fx.SID: cut}, stopped, {fx.SID: "busy"})[fx.SID].status == "running"
    assert api._with_turns({fx.SID: cut}, {fx.SID: _row()}, {})[fx.SID].status == "running"


def test_a_refused_send_is_the_tiles_failed_turn_unless_one_runs(
    sysroot: Path, launches: _Launches, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A send queued offline and refused on delivery shows its reason on the tile (C18)."""
    (sysroot / fx.CWD.lstrip("/")).mkdir(parents=True)
    fx.write(fx.projects_dir(sysroot), fx.session("DONE: ok"))
    monkeypatch.setattr(live, "running", lambda *_a: {fx.SID: "idle"})
    monkeypatch.setattr(sendguard, "places", lambda *_a: {fx.SID: where.Place("Terminator")})
    refused = phoneturn.send(fx.SID, "queued while offline")
    assert (refused.refused, refused.summary) == (True, TERMINATOR)
    assert not launches.calls
    row = phonestore.load()[fx.SID]
    assert phonestore.turn(row) == {
        "state": phonestore.FAILED,
        "reason": TERMINATOR,
        "origin": "web",
        "started": row["started"],
        "ended": row["started"],
    }
    assert not phonestore.waiting(row)
    monkeypatch.setattr(live, "running", lambda *_a: {})
    monkeypatch.setattr(sendguard, "places", lambda *_a: {})
    assert phoneturn.send(fx.SID, "now from the phone").ok
    assert phoneturn.send(fx.SID, "a second one").summary == sendguard.RUNNING
    assert phonestore.load()[fx.SID]["state"] == phonestore.RUNNING


def test_b6f1e5cb_a_send_says_no_to_the_prompt_it_would_wait_behind(
    sysroot: Path, launches: _Launches, monkeypatch: pytest.MonkeyPatch
) -> None:
    """His "then do it" waited 2 more minutes behind Claude Code's prompt (2026-12-29)."""
    (sysroot / fx.CWD.lstrip("/")).mkdir(parents=True)
    fx.write(fx.projects_dir(sysroot), fx.session("DONE: ok"))
    did: list[tuple[str, ...]] = []
    monkeypatch.setattr(asking, "dismiss", lambda pane: did.append(("no", pane)))
    monkeypatch.setattr(keys, "send", lambda pane, text: did.append(("type", pane, text)))
    monkeypatch.setattr(live, "running", lambda *_a: {fx.SID: "waiting"})
    monkeypatch.setattr(sendguard, "places", lambda *_a: {fx.SID: PANE})
    assert phoneturn.send(fx.SID, "then do it").ok
    assert did == [("type", "1a0b134a-0", "then do it"), ("no", "1a0b134a-0")]  # queued, then read at once
    assert not launches.calls


def test_a_send_to_a_claude_in_a_board_pane_is_typed_into_it(
    sysroot: Path, launches: _Launches, monkeypatch: pytest.MonkeyPatch
) -> None:
    """kuhy (2026-12-14): "i would like those sessions to be runnable and interactable through the app"."""
    (sysroot / fx.CWD.lstrip("/")).mkdir(parents=True)
    fx.write(fx.projects_dir(sysroot), fx.session("DONE: ok"))
    typed: list[tuple[str, str]] = []
    monkeypatch.setattr(keys, "send", lambda pane, text: typed.append((pane, text)))
    monkeypatch.setattr(live, "running", lambda *_a: {fx.SID: "busy"})
    monkeypatch.setattr(sendguard, "places", lambda *_a: {fx.SID: PANE})
    phonestore.put(fx.SID, _row(phonestore.FAILED, reason="open in a terminal on the PC", ended=1.0, seen=True))
    sent = phoneturn.send(fx.SID, "this task does not seem to be doing anything")
    assert (sent.ok, sent.summary) == (True, "Sent.")
    assert typed == [("1a0b134a-0", "this task does not seem to be doing anything")]
    assert not launches.calls  # no headless turn: the pane's own claude takes it
    row = phonestore.load()[fx.SID]
    assert (row["state"], row["reason"]) == (phonestore.ENDED, None)  # the old refusal leaves its tile

    def refuse(pane: str, text: str) -> None:
        del pane, text
        msg = "tmux paste-buffer failed: no such pane"
        raise RuntimeError(msg)

    monkeypatch.setattr(keys, "send", refuse)
    failed = phoneturn.send(fx.SID, "again")
    assert (failed.ok, failed.refused, failed.summary) == (False, False, "Could not type into its terminal.")
    assert not launches.calls
