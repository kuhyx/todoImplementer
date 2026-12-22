"""A Send to a session the context cap handed off starts the session that continues it (`term/capped.py`)."""

from __future__ import annotations

import json
import os
import time
from typing import TYPE_CHECKING

import pytest
from schedfakes import CARD, boot, state, wait
from test_term_card import Tmux
from todoimpl.term import capped, driver, host, keys, shellpane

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


def test_a_handoff_counts_once_the_continuation_had_its_time(tmp_path: Path) -> None:
    assert capped.handoff("s1", folder=tmp_path) is None
    _handoff(tmp_path, "s1", age=5)
    assert capped.handoff("s1", folder=tmp_path) is None  # the in-place session is still coming up
    path = _handoff(tmp_path, "s1", age=capped.SETTLE + 1)
    assert capped.handoff("s1", folder=tmp_path) == path
    assert capped.prompt(path, "look [Image #1]") == f"Implement {path}\n\nlook [Image #1]"
    assert capped.prompt(path, None) == f"Implement {path}"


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
        assert tmux.started[-1][2] == f'claude "$(<{run_dir / host.PROMPT})"'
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
