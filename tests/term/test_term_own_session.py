"""A card shows its own session, not one that session started (c37edd04-0, 2026-12-23).

The card's Claude tested a live `claude`, which inherited `TODOIMPL_RUN_DIR` and wrote itself into the card's
`term.json`. Its transcript was deleted with the test, so the card said Working for 9 h over an empty sheet.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from todoimpl.board.needs import UNASKED, needs
from todoimpl.board.state import RunState
from todoimpl.board.status import Status, compute
from todoimpl.term import status
from todoimpl.term.hooks import ti_status

NOW = 1_797_000_000.0
SHELL, CLAUDE, SERVER = (30, "zsh"), (20, "claude"), (10, "tmux: server")
TMUX = "/tmp/tmux-1000/todoimpl,10,29"  # noqa: S108 - a name, no file


@pytest.mark.parametrize(
    ("chain", "tmux", "mine"),
    [
        ([SHELL, CLAUDE, (15, "zsh"), SERVER, (5, "systemd")], TMUX, True),
        ([SHELL, (28, "claude"), (25, "zsh"), CLAUDE, (15, "zsh"), SERVER], TMUX, False),  # nested
        ([SHELL, (28, "claude"), (5, "systemd")], TMUX, False),  # started detached
        ([(28, "claude"), (12, "tmux: server")], "/tmp/tmux-1000/cc-lens,12,0", False),  # in its own tmux
        ([SHELL, CLAUDE], None, True),  # no tmux (a test, another host): nothing says otherwise
        ([], TMUX, True),  # no /proc
    ],
)
def test_only_the_claude_right_under_the_boards_tmux_is_the_cards(
    chain: list[tuple[int, str]], tmux: str | None, *, mine: bool
) -> None:
    assert ti_status.own(chain, tmux) is mine


def test_the_processes_above_are_read_nearest_first(tmp_path: Path) -> None:
    for pid, name, parent in ((30, "tmux: server) x", 20), (20, "claude", 1)):
        (tmp_path / str(pid)).mkdir()
        (tmp_path / str(pid) / "stat").write_text(f"{pid} ({name}) S {parent} 1 1", encoding="utf-8")
    assert ti_status.above(30, tmp_path) == [(30, "tmux: server) x"), (20, "claude")]
    assert ti_status.above(99, tmp_path) == []


def _hook(run_dir: Path, monkeypatch: pytest.MonkeyPatch, event: dict[str, object]) -> None:
    monkeypatch.setenv("TODOIMPL_RUN_DIR", str(run_dir))
    monkeypatch.setattr(ti_status.sys, "stdin", SimpleNamespace(read=lambda: json.dumps(event)))
    assert ti_status.main() == 0


def test_a_nested_session_writes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ti_status, "own", lambda _chain, _tmux: False)
    _hook(tmp_path, monkeypatch, {"hook_event_name": "SessionStart", "session_id": "nested"})
    assert not (tmp_path / status.FILE).exists()


def test_the_cards_next_event_takes_back_a_file_whose_transcript_is_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ti_status, "own", lambda _chain, _tmux: True)
    (tmp_path / status.FILE).write_text(json.dumps({"session_id": "nested", "transcript": "/gone.jsonl"}))
    mine = tmp_path / "m.jsonl"
    stop = {"hook_event_name": "Stop", "session_id": "mine", "transcript_path": str(mine)}
    _hook(tmp_path, monkeypatch, stop)
    assert status.read_term(tmp_path)["session_id"] == "nested"  # no transcript of its own either
    mine.touch()
    _hook(tmp_path, monkeypatch, stop)
    data = status.read_term(tmp_path)
    assert (data["session_id"], data["transcript"]) == ("mine", str(mine))


def _event(run_dir: Path, sid: str, kind: str, **extra: object) -> dict[str, object]:
    path = str(run_dir / f"{sid}.jsonl")
    return {"hook_event_name": kind, "session_id": sid, "transcript_path": path, **extra}


LATE = [
    ("Notification", {"notification_type": "idle_prompt", "message": "Claude is waiting for your input"}),
    ("Stop", {"last_assistant_message": "old words"}),
    ("UserPromptSubmit", {"prompt": "yes we are done"}),
    ("UserPromptSubmit", {"prompt": "go on"}),
    ("SessionEnd", {"reason": "other"}),
]


@pytest.mark.parametrize("written", [True, False])
def test_ba5c3ff1_the_claude_that_handed_off_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, written: bool
) -> None:
    """2026-12-24: its idle notification, 60 s after the handoff, took the card back to "says done".

    `written`: whether the new session's transcript is on disk yet; it is not needed in the first seconds.
    """
    monkeypatch.setattr(ti_status, "own", lambda _chain, _tmux: True)
    now = [NOW]
    monkeypatch.setattr(ti_status.time, "time", lambda: now[0])
    (tmp_path / "old.jsonl").touch()
    _hook(tmp_path, monkeypatch, _event(tmp_path, "old", "SessionStart", source="startup"))
    _hook(tmp_path, monkeypatch, _event(tmp_path, "old", "UserPromptSubmit", prompt="blocked at 150k"))
    _hook(tmp_path, monkeypatch, _event(tmp_path, "new", "SessionStart", source="startup"))
    if written:
        (tmp_path / "new.jsonl").touch()
    _hook(tmp_path, monkeypatch, _event(tmp_path, "new", "UserPromptSubmit", prompt="continue"))
    file = tmp_path / status.FILE
    before = file.read_text(encoding="utf-8")
    os.utime(file, (NOW, NOW))
    now[0] = NOW + (60 if written else 5)
    for kind, extra in LATE:
        _hook(tmp_path, monkeypatch, _event(tmp_path, "old", kind, **extra))
    assert file.read_text(encoding="utf-8") == before
    assert file.stat().st_mtime == NOW  # not even rewritten
    assert json.loads(before)["session_id"] == "new"


@pytest.mark.parametrize("source", ["resume", "clear", "compact", "startup"])
def test_a_session_start_changes_the_cards_session(tmp_path: Path, source: str) -> None:
    data = ti_status.update({}, _event(tmp_path, "a", "SessionStart", source="startup"), NOW)
    ti_status.update(data, _event(tmp_path, "a", "SessionEnd", reason=source), NOW + 1)
    ti_status.update(data, _event(tmp_path, "b", "SessionStart", source=source), NOW + 2)
    assert (data["session_id"], data["source"]) == ("b", source)
    assert "ended_at" not in data


def test_an_unknown_session_is_taken_from_any_event(tmp_path: Path) -> None:
    data = ti_status.update({"stop_at": NOW}, _event(tmp_path, "a", "SessionEnd", reason="other"), NOW)
    assert (data["session_id"], data["transcript"]) == ("a", str(tmp_path / "a.jsonl"))


def test_the_hook_waits_as_long_for_a_transcript_as_the_board_does() -> None:
    assert ti_status.STARTUP == status.STARTUP


def _gone(run_dir: Path, **term: object) -> None:
    data = {"session_id": "nested", "transcript": str(run_dir / "gone.jsonl"), "started_at": NOW - 600}
    data |= {"prompt_at": NOW - 590, **term}
    (run_dir / status.FILE).write_text(json.dumps(data), encoding="utf-8")


def test_a_file_that_names_a_deleted_transcript_reads_as_the_cards_own_session(tmp_path: Path) -> None:
    _gone(tmp_path)
    cwd = status.UNSAFE.sub("-", str(tmp_path / "wt"))
    folder = Path(os.environ["HOME"]) / ".claude" / "projects" / cwd
    folder.mkdir(parents=True)
    said = {"type": "assistant", "message": {"content": [{"type": "text", "text": "All shipped."}]}}
    for name, age in (("older", 900), ("mine", 500)):
        path = folder / f"{name}.jsonl"
        path.write_text(f"{json.dumps(said)}\n{json.dumps({'type': 'system', 'subtype': 'turn_duration'})}\n")
        os.utime(path, (NOW - age, NOW - age))
    view = status.read(tmp_path, alive=True, now=NOW)
    assert (view.kind, view.text, view.session_id) == ("finished", "All shipped.", "mine")
    assert view.transcript == str(folder / "mine.jsonl")


def test_a_session_with_no_transcript_anywhere_is_lost_not_working(tmp_path: Path) -> None:
    _gone(tmp_path)
    assert status.read(tmp_path, alive=True, now=NOW, screen=lambda: "❯ hi").as_dict() == {
        "kind": "lost", "text": "❯ hi", "session_id": "nested", "transcript": str(tmp_path / "gone.jsonl"),
    }  # fmt: skip
    _gone(tmp_path, started_at=NOW - 2)  # its transcript comes with the first prompt
    assert status.read(tmp_path, alive=True, now=NOW, screen=lambda: "❯ hi").kind == "working"


@pytest.mark.parametrize("prompt_at", [None, NOW - 900])  # never, or before the session that runs now
def test_21b9c44a_a_session_nobody_asked_anything_lost_no_transcript(
    tmp_path: Path, prompt_at: float | None
) -> None:
    _gone(tmp_path, prompt_at=prompt_at)
    view = status.read(tmp_path, alive=True, now=NOW, screen=lambda: '❯ Try "fix lint errors"')
    assert (view.kind, view.text) == ("needs", UNASKED)
    dialog = "Trust this repository?\n❯ 1. Yes\n  2. No"
    view = status.read(tmp_path, alive=True, now=NOW, screen=lambda: dialog)
    assert (view.kind, view.text) == ("blocked", dialog.replace("  ", ""))


def test_a_lost_card_needs_him_and_says_why() -> None:
    run = RunState(task_id="c37edd04-0", stage="term", extra={"term": {"kind": "lost", "text": "❯ hi"}})
    card = SimpleNamespace(id="c37edd04-0", title="x", body="", repo="kuhyx/x", status="todo", parts=())
    assert compute(card, run, live=False, limit_until=None) == Status.NEEDS_YOU
    assert "lost this session's transcript" in needs(run).text
    assert "❯ hi" in needs(run).text


@pytest.mark.parametrize("fresh", [False, True])
def test_a_session_from_before_the_build_queue_env_gets_it_at_its_next_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, fresh: bool
) -> None:
    """2026-12-23: open cards kept building outside the queue; a handoff keeps the env the shell began with."""
    monkeypatch.setattr(ti_status, "own", lambda _chain, _tmux: True)
    target = tmp_path / "claude-env.sh"
    monkeypatch.setenv("CLAUDE_ENV_FILE", str(target))
    monkeypatch.delenv("TODOIMPL_BUILD_CARD", raising=False)
    if fresh:
        monkeypatch.setenv("TODOIMPL_BUILD_CARD", "c-0")  # `host.card_env` gave it all
    start = {"hook_event_name": "SessionStart", "session_id": "s"}
    _hook(tmp_path, monkeypatch, start)
    assert not target.exists()  # nothing kept for this card
    (tmp_path / ti_status.ENV_FILE).write_text("export TODOIMPL_BUILD_CARD=c-0\n", encoding="utf-8")
    _hook(tmp_path, monkeypatch, {**start, "hook_event_name": "Stop"})
    assert not target.exists()
    _hook(tmp_path, monkeypatch, start)
    assert target.exists() is not fresh
    if not fresh:
        assert target.read_text(encoding="utf-8") == f". {tmp_path / ti_status.ENV_FILE}\n"
