"""A Send to a session the context cap handed off starts the session that continues it (`term/capped.py`)."""

from __future__ import annotations

import json
import os
import time
from typing import TYPE_CHECKING

import pytest
from schedfakes import CARD, boot, state, wait
from test_term_card import Tmux
from todoimpl.term import capped, driver, held, host, inputbox, keys, shellpane, status, watch

if TYPE_CHECKING:
    from pathlib import Path

    from runnerfakes import Env


@pytest.fixture
def tmux(world: Env, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Tmux:
    fake = Tmux()
    monkeypatch.setattr(host, "start", fake.start)
    monkeypatch.setattr(host, "kill", fake.kill)
    monkeypatch.setattr(host, "alive", lambda card: card in fake.live)
    monkeypatch.setattr(keys, "send", lambda card, text: fake.typed.append((card, text)))
    monkeypatch.setattr(capped, "HANDOFF_DIR", tmp_path / "handoff")
    monkeypatch.setattr(capped, "PROC", tmp_path / "proc")
    world.root.mkdir(parents=True, exist_ok=True)
    (world.root / driver.SWITCH).touch()
    return fake


def _handoff(folder: Path, sid: str, age: float) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"auto-{sid}.md"
    path.write_text("# Continue\n", encoding="utf-8")
    old = time.time() - age
    os.utime(path, (old, old))
    return path


def _launcher(proc: Path, handoff: Path) -> Path:
    """Write the /proc entry of the launcher that waits to continue `handoff`; return it."""
    entry = proc / "4242" / "cmdline"
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_bytes(b"\0".join([b"python3", b"/x/" + capped.LAUNCHER, os.fsencode(handoff), b"/wt", b""]))
    return entry


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return the handoff folder; /proc is empty."""
    monkeypatch.setattr(capped, "HANDOFF_DIR", tmp_path / "handoff")
    monkeypatch.setattr(capped, "PROC", tmp_path / "proc")
    return tmp_path / "handoff"


def test_a_handoff_counts_once_the_continuation_had_its_time(folder: Path) -> None:
    assert capped.handoff("s1") is None
    assert not capped.pending("s1")
    assert not capped.pending(None)
    _handoff(folder, "s1", age=5)
    assert capped.handoff("s1") is None  # the in-place session is still coming up
    assert capped.pending("s1")
    path = _handoff(folder, "s1", age=capped.SETTLE + 1)
    assert capped.handoff("s1") == path
    assert not capped.pending("s1")
    assert capped.prompt(path, "look [Image #1]") == f"Implement {path}\n\nlook [Image #1]"
    assert capped.prompt(path, None) == f"Implement {path}"


def test_21b9c44a_a_handoff_is_pending_while_its_launcher_waits(folder: Path, tmp_path: Path) -> None:
    path = _handoff(folder, "s1", age=capped.SETTLE + 1)
    entry = _launcher(tmp_path / "proc", folder / "auto-other.md")
    assert not capped.pending("s1")  # another session's launcher
    _launcher(tmp_path / "proc", path)
    assert capped.pending("s1")
    assert capped.handoff("s1") is None
    _handoff(folder, "s1", age=capped.WAIT + 1)
    assert capped.handoff("s1") == path  # it serves a taken-over terminal, or hangs
    _handoff(folder, "s1", age=capped.SETTLE + 1)
    entry.unlink()
    assert capped.handoff("s1") == path


def test_21b9c44a_a_card_whose_session_hands_off_is_working(folder: Path, tmp_path: Path) -> None:
    """kuhy, 2026-12-24: "thars funny now YOU are in needs me category"."""
    run = tmp_path / "run"
    run.mkdir()
    path = tmp_path / "t.jsonl"
    records = [
        {"type": "user", "message": {"content": "go"}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Handed off."}]}},
        {"type": "system", "subtype": "turn_duration"},
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    os.utime(path, (time.time() - 60, time.time() - 60))
    term = {"session_id": "s1", "transcript": str(path)}
    (run / status.FILE).write_text(json.dumps(term), encoding="utf-8")
    assert status.read(run, alive=True, now=time.time()).kind == "finished"
    handoff = _handoff(folder, "s1", age=capped.SETTLE + 30)
    entry = _launcher(tmp_path / "proc", handoff)
    assert status.read(run, alive=True, now=time.time()).kind == "working"
    entry.unlink()  # no session came: now it does wait for him
    assert status.read(run, alive=True, now=time.time()).kind == "finished"


def _term(run_dir: Path, sid: str, started: float) -> None:
    term = {"session_id": sid, "started_at": started}
    (run_dir / status.FILE).write_text(json.dumps(term), encoding="utf-8")


def test_21b9c44a_a_send_during_the_handoff_goes_to_the_session_that_continues(
    world: Env, tmux: Tmux, folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """His Send ended the pane, its background agents too, and started a second one beside the launcher's."""
    box = {"ready": False}
    monkeypatch.setattr(inputbox, "ready", lambda _card: box["ready"])
    monkeypatch.setattr(watch, "start", lambda *_a: None)  # the test takes its steps itself
    sched, _ = boot(world)
    try:
        sched.start(CARD)
        wait(lambda: state(world).stage == driver.STAGE)
        run_dir, begun = world.root / CARD, len(tmux.started)
        now = time.time()
        _term(run_dir, "s1", now - 9000)
        assert not watch.hand_over(world.root, CARD, now)  # nothing held
        entry = _launcher(tmp_path / "proc", _handoff(folder, "s1", age=capped.SETTLE + 30))
        sched.send(CARD, "one")
        sched.send(CARD, "two")
        assert not watch.hand_over(world.root, CARD, now)
        assert (tmux.typed, tmux.killed, len(tmux.started)) == ([], [], begun)

        entry.unlink()
        _term(run_dir, "s2", now)  # the continuation is up, its input box not yet
        assert not watch.hand_over(world.root, CARD, now + 1)
        sched.send(CARD, "three")  # behind the held ones, never before them
        assert tmux.typed == []
        box["ready"] = True
        assert watch.hand_over(world.root, CARD, now + 4)
        assert tmux.typed == [(CARD, "one\n\ntwo\n\nthree")]
        assert (tmux.killed, len(tmux.started)) == ([], begun)
        assert not watch.hand_over(world.root, CARD, now + 7)
        sched.send(CARD, "four")
        assert tmux.typed[-1] == (CARD, "four")
    finally:
        sched.close()


def test_21b9c44a_a_held_message_waits_no_longer_than_a_minute_for_the_input_box(
    folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(inputbox, "ready", lambda _card: False)
    monkeypatch.setattr(host, "alive", lambda _card: True)
    now = time.time()
    _term(tmp_path, "s2", now)
    assert not held.due(tmp_path, CARD, now + 1)
    assert held.due(tmp_path, CARD, now + held.BOX_WAIT + 1)
    _handoff(folder, "s2", age=5)  # that one hit the cap at once: wait for the next
    assert not held.due(tmp_path, CARD, now + held.BOX_WAIT + 1)


def test_21b9c44a_a_held_message_starts_the_session_that_never_came(
    world: Env, tmux: Tmux, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(watch, "start", lambda *_a: None)
    sched, _ = boot(world)
    try:
        sched.start(CARD)
        wait(lambda: state(world).stage == driver.STAGE)
        run_dir = world.root / CARD
        _term(run_dir, "s1", time.time() - 9000)
        _handoff(folder, "s1", age=5)
        sched.send(CARD, "one")
        path = _handoff(folder, "s1", age=capped.SETTLE + 1)
        assert watch.hand_over(world.root, CARD, time.time())
        assert (tmux.typed, tmux.killed) == ([], [CARD])
        assert (run_dir / host.PROMPT).read_text(encoding="utf-8") == f"Implement {path}\n\none"
        assert held.texts(run_dir) == []
    finally:
        sched.close()


def test_21b9c44a_a_fresh_start_takes_the_held_messages(world: Env, tmux: Tmux) -> None:
    """Cancelled mid-handoff and started again: its prompt has them, they do not turn up halfway."""
    run_dir = world.root / CARD
    run_dir.mkdir(parents=True, exist_ok=True)
    held.add(run_dir, "one more thing")
    sched, _ = boot(world)
    try:
        sched.start(CARD)
        wait(lambda: state(world).stage == driver.STAGE)
        assert (run_dir / host.PROMPT).read_text(encoding="utf-8").endswith("\n\none more thing")
        assert held.texts(run_dir) == []
        assert tmux.typed == []
    finally:
        sched.close()


def test_0a14297a_a_send_to_a_capped_session_continues_it_from_the_handoff(
    world: Env, tmux: Tmux, tmp_path: Path
) -> None:
    """kuhy, 2026-12-22: "i send two images but they never landed ... there is no sign of my request"."""
    sched, _ = boot(world)
    try:
        sched.start(CARD)
        wait(lambda: state(world).stage == driver.STAGE)
        run_dir = world.root / CARD
        (run_dir / "term.json").write_text(json.dumps({"session_id": "s1"}), encoding="utf-8")
        sched.send(CARD, "first")
        assert tmux.typed == [(CARD, "first")]  # a live session that was never capped takes it typed

        path = _handoff(tmp_path / "handoff", "s1", age=capped.SETTLE + 1)
        sched.send(CARD, "[Image #1] [Image #2]")
        assert tmux.typed == [(CARD, "first")]  # the capped pane would refuse it
        assert tmux.killed == [CARD]
        system = f'--append-system-prompt "$(<{run_dir / driver.SYSTEM})"'  # every session gets the board's lines
        assert tmux.started[-1][2] == f'claude {system} "$(<{run_dir / host.PROMPT})"'
        prompt = (run_dir / host.PROMPT).read_text(encoding="utf-8")
        assert prompt == f"Implement {path}\n\n[Image #1] [Image #2]"

        tmux.live.clear()  # an ended capped session: no `claude --resume s1` either
        sched.send(CARD, "again")
        assert "--resume" not in tmux.started[-1][2]
        assert (run_dir / host.PROMPT).read_text(encoding="utf-8").endswith("\n\nagain")
    finally:
        sched.close()


def test_21b9c44a_a_send_to_a_pane_a_shell_reads_resumes_the_session(
    world: Env, tmux: Tmux, monkeypatch: pytest.MonkeyPatch
) -> None:
    """kuhy, 2026-12-22: "it shows sending but when i close it and reopen it tops showing sending"."""
    sched, _ = boot(world)
    try:
        sched.start(CARD)
        wait(lambda: state(world).stage == driver.STAGE)
        (world.root / CARD / "term.json").write_text(json.dumps({"session_id": "s2"}), encoding="utf-8")
        monkeypatch.setattr(shellpane, "clear", lambda card: tmux.kill(card) or True)
        sched.send(CARD, "still failed")
        assert tmux.typed == []
        assert "--resume s2" in tmux.started[-1][2]
        assert "still failed" in tmux.started[-1][2]
    finally:
        sched.close()
