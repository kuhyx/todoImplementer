"""A card as a terminal session (DOCS-term.md): Start runs ti-<card>, Send types in, Done or Cancel end it."""

from __future__ import annotations

import json
import os
import time
from typing import TYPE_CHECKING, Any

import pytest
from runnerfakes import Env, task
from schedfakes import CARD, boot, state, wait
from todoimpl import effortpick
from todoimpl.board import state as store
from todoimpl.board.card import current_line
from todoimpl.board.needs import needs
from todoimpl.board.status import Column, Status, column, compute, term_kind
from todoimpl.term import driver, host, keys, watch

if TYPE_CHECKING:
    from pathlib import Path


SYSTEM = '--append-system-prompt "$(<{})"'  # the board's lines, out of his transcript


class Tmux:
    """A fake tmux: who started, typed into or killed which card."""

    def __init__(self) -> None:
        self.started: list[tuple[str, Path, str]] = []
        self.typed: list[tuple[str, str]] = []
        self.killed: list[str] = []
        self.live: set[str] = set()

    def start(self, card: str, cwd: Path, _run_dir: Path, line: str) -> None:
        self.started.append((card, cwd, line))
        self.live.add(card)

    def kill(self, card: str) -> None:
        self.killed.append(card)
        self.live.discard(card)


@pytest.fixture
def tmux(world: Env, monkeypatch: pytest.MonkeyPatch) -> Tmux:
    fake = Tmux()
    monkeypatch.setattr(host, "start", fake.start)
    monkeypatch.setattr(host, "kill", fake.kill)
    monkeypatch.setattr(host, "alive", lambda card: card in fake.live)
    monkeypatch.setattr(keys, "send", lambda card, text: fake.typed.append((card, text)))
    monkeypatch.setattr(keys, "CONFIRM_WAIT", 0.0)  # no "Switch model?" dialog to watch for
    world.root.mkdir(parents=True, exist_ok=True)
    (world.root / driver.SWITCH).touch()
    return fake


def _session(run_dir: Path, records: list[dict[str, Any]], *, age: float = 60.0) -> None:
    transcript = run_dir / "t.jsonl"
    transcript.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    old = time.time() - age
    os.utime(transcript, (old, old))
    term = {"session_id": "s1", "transcript": str(transcript)}
    (run_dir / "term.json").write_text(json.dumps(term), encoding="utf-8")


def _settled(reply: str) -> list[dict[str, Any]]:
    return [
        {"type": "user", "message": {"role": "user", "content": "Add hello file"}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": reply}]}},
        {"type": "system", "subtype": "turn_duration"},
    ]


def test_start_opens_a_session_with_the_note_and_send_types_into_it(world: Env, tmux: Tmux) -> None:
    sched, _ = boot(world, body="Make it say hi")
    try:
        sched.start(CARD)
        wait(lambda: state(world).stage == driver.STAGE)
        card, cwd, line = tmux.started[0]
        st = state(world)
        assert card == CARD
        assert st.worktree is not None
        assert cwd == world.root / CARD / "wt" or str(cwd) == st.worktree
        assert line == f'claude --append-system-prompt "$(<{world.root / CARD / driver.SYSTEM})" "$(<{world.root / CARD / host.PROMPT})"'
        prompt = (world.root / CARD / host.PROMPT).read_text(encoding="utf-8")
        assert prompt.startswith("Add hello file\n\nMake it say hi")
        assert compute(task(), st, live=False, limit_until=None) == Status.WORKING  # not read yet
        sched.send(CARD, "  it's plugged in  ")
        assert tmux.typed == [(CARD, "it's plugged in")]
        assert not (world.root / CARD / "inbox.json").exists()  # typed, not queued for a next turn
    finally:
        sched.close()


def test_the_watch_reads_finished_and_needs_and_send_resumes_an_ended_session(world: Env, tmux: Tmux) -> None:
    sched, _ = boot(world)
    try:
        sched.start(CARD)
        wait(lambda: state(world).stage == driver.STAGE)
        run_dir = world.root / CARD
        _session(run_dir, _settled("All done: hello.txt says hi."))
        published: list[dict[str, Any]] = []
        assert watch.refresh(world.root, CARD, time.time(), lambda _c, e: published.append(e))
        st = state(world)
        status = compute(task(), st, live=False, limit_until=None)
        assert status == Status.FINISHED
        assert column(status) == Column.NEEDS_YOU  # its claim is kuhy's to check (2026-12-15)
        assert current_line(status, st, None, time.time()) == "says done: All done: hello.txt says hi."
        assert published == [{"type": "stage", "stage": "term", "term": "finished"}]
        assert not watch.refresh(
            world.root, CARD, time.time(), lambda _c, e: published.append(e)
        )  # no change

        _session(run_dir, _settled("Built it. What you need to do:\n1. Plug in the Pixel\n2. Tap Allow"))
        watch.refresh(world.root, CARD, time.time(), lambda _c, _e: None)
        st = state(world)
        assert compute(task(), st, live=False, limit_until=None) == Status.NEEDS_YOU
        assert "Plug in the Pixel" in needs(st).text

        tmux.live.clear()  # claude exited
        watch.refresh(world.root, CARD, time.time(), lambda _c, _e: None)
        assert compute(task(), state(world), live=False, limit_until=None) == Status.FINISHED
        sched.send(CARD, "go on")
        assert tmux.started[-1][2] == f"claude {SYSTEM.format(world.root / CARD / driver.SYSTEM)} --resume s1 'go on'"
    finally:
        sched.close()


def test_a_model_pick_types_slash_model_and_cancel_kills_the_session(world: Env, tmux: Tmux) -> None:
    sched, _ = boot(world)
    try:
        sched.start(CARD)
        wait(lambda: state(world).stage == driver.STAGE)
        _session(world.root / CARD, _settled("Hi"))  # its SessionStart hook ran
        sched.set_model(CARD, "claude-opus-5-5")  # an old id: its family's newest (modelfeed)
        assert tmux.typed == [(CARD, "/model claude-opus-5-6")]
        assert state(world).extra["model_pin"] == "claude-opus-5-6"
        assert len(tmux.started) == 1  # the session switched in place, no restart
        sched.cancel(CARD)
        assert tmux.killed == [CARD]
        wait(lambda: state(world).stage == "cancelled")
    finally:
        sched.close()


def test_c7a42fa0_a_card_started_again_is_not_still_stuck(world: Env, tmux: Tmux) -> None:
    # The phone got "a card needs you" 4 s after a Start: the new session still had the view of the stuck one.
    sched, _ = boot(world)
    try:
        sched.start(CARD)
        wait(lambda: state(world).stage == driver.STAGE)
        st = state(world)
        st.extra[watch.KEY] = {"kind": "blocked", "text": "trust this folder?"}
        store.save(world.root / CARD, st)
        sched.cancel(CARD)
        wait(lambda: state(world).stage == "cancelled")
        sched.start(CARD)
        wait(lambda: state(world).stage == driver.STAGE)
        assert len(tmux.started) == 2
        assert term_kind(state(world)) == ""
    finally:
        sched.close()


def test_b5c887e4_an_effort_pick_types_slash_effort_and_a_restart_runs_at_it(
    world: Env, tmux: Tmux, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(keys, "SAVE_WAIT", 0.0)  # no settings.json to put back
    sched, _ = boot(world)
    try:
        sched.set_effort(CARD, "max")  # Backlog: only saved
        assert effortpick.read(world.root / CARD) == "max"
        sched.start(CARD)
        wait(lambda: state(world).stage == driver.STAGE)
        assert tmux.started[0][2] == f'claude --effort max --append-system-prompt "$(<{world.root / CARD / driver.SYSTEM})" "$(<{world.root / CARD / host.PROMPT})"'
        assert state(world).extra[effortpick.PIN] == "max"
        _session(world.root / CARD, _settled("Hi"))  # its SessionStart hook ran
        sched.set_effort(CARD, "low")
        assert tmux.typed == [(CARD, "/effort low")]
        assert state(world).extra[effortpick.PIN] == "low"
        assert len(tmux.started) == 1  # switched in place
        sched.set_effort(CARD, effortpick.DEFAULT)
        assert effortpick.PIN not in state(world).extra
        assert tmux.typed[-1][1].startswith("/effort ")  # back to his settings' level
    finally:
        sched.close()


def test_a_session_tmux_refuses_fails_with_the_reason(
    world: Env, tmux: Tmux, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_a: object) -> None:
        msg = "tmux could not start ti-abcd1234-0: no server"
        raise RuntimeError(msg)

    monkeypatch.setattr(host, "start", refuse)
    sched, _ = boot(world)
    try:
        sched.start(CARD)
        wait(lambda: state(world).stage == "failed")
        st = state(world)
        assert (
            st.error == "The terminal session could not start: tmux could not start ti-abcd1234-0: no server"
        )
        assert st.extra["failed_stage"] == driver.STAGE
    finally:
        sched.close()


def test_a_model_pick_before_the_first_hook_starts_the_session_again_on_it(world: Env, tmux: Tmux) -> None:
    """7d988c9f-0: the session sat at Claude Code's trust dialog; `/model` + Enter there means "No, exit"."""
    sched, _ = boot(world)
    try:
        sched.start(CARD)
        wait(lambda: state(world).stage == driver.STAGE)
        sched.set_model(CARD, "claude-opus-5-5")
        assert tmux.typed == []
        assert tmux.killed == [CARD]
        assert len(tmux.started) == 2
        assert tmux.started[-1][2] == f'claude --model claude-opus-5-6 --append-system-prompt "$(<{world.root / CARD / driver.SYSTEM})" "$(<{world.root / CARD / host.PROMPT})"'
        assert state(world).extra["model_pin"] == "claude-opus-5-6"
    finally:
        sched.close()
