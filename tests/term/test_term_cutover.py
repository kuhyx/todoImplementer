"""Cutover: a card the old pipeline ran goes on in its own Claude session in tmux (DOCS-term.md)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from todoimpl.board import state as store
from todoimpl.board.state import RunState
from todoimpl.runner import orphans
from todoimpl.runner.pipeline import Ctx
from todoimpl.term import cutover, host
from todoimpl.term import driver as term_driver
from todoimpl.todo_mcp.items import Item

if TYPE_CHECKING:
    from pathlib import Path

SID = "76135eda-40a2-41e2-a430-da388312c31c"


def _item() -> Item:
    return Item(note_id="7ea3770e", index=0, title="Budget", body="spread it", repo=None, status="open",
                done_check=None)  # fmt: skip


def _ctx(root: Path, run_dir: Path, *, cancelled: bool = False) -> tuple[Ctx, list]:
    seen: list[dict[str, Any]] = []
    ctx = Ctx(
        root, run_dir, None, seen.append, lambda _h: None, lambda: 1.0, lambda: cancelled, 1.0,  # type: ignore[arg-type]
        list,
    )  # fmt: skip
    return ctx, seen


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Record each tmux start as (card, claude line) instead of running tmux."""
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(host, "alive", lambda _card: False)
    monkeypatch.setattr(host, "start", lambda card, _cwd, _run, line: calls.append((card, line)))
    return calls


def test_moves_only_a_pipeline_card_with_a_session() -> None:
    assert cutover.moves(RunState("c-0", "implement", session_id=SID), term_driver.STAGE)
    assert not cutover.moves(RunState("c-0", "implement"), term_driver.STAGE)  # never ran: a fresh session
    assert not cutover.moves(RunState("c-0", "term", session_id=SID), term_driver.STAGE)
    failed = RunState("c-0", "failed", session_id=SID, extra={"failed_stage": "term"})
    assert not cutover.moves(failed, term_driver.STAGE)  # its terminal start failed: Retry starts it again


def test_the_prompt_is_the_notice_then_his_notes_a_restate_or_continue() -> None:
    def rest(st: RunState, notes: list[str]) -> str:
        text = cutover.text_of(st, notes)
        assert text.startswith(cutover.NOTICE)  # old board rules ("never push") no longer hold
        return text.removeprefix(cutover.NOTICE).strip()

    assert rest(RunState("c-0", "implement", last_tag="A"), ["use the API"]) == "use the API"
    assert rest(RunState("c-0", "implement", last_tag="A"), []) == cutover.RESTATE
    assert rest(RunState("c-0", "implement", last_tag="Q"), []) == cutover.RESTATE
    assert rest(RunState("c-0", "implement"), []) == "continue"


def test_a_working_card_resumes_its_own_session_with_continue(tmp_path: Path, started: list) -> None:
    run_dir = tmp_path / "7ea3770e-0"
    run_dir.mkdir()
    st = RunState("7ea3770e-0", "implement", session_id=SID, worktree=str(run_dir))
    ctx, seen = _ctx(tmp_path, run_dir)
    term_driver.TermDriver(ctx, st, _item()).run()
    assert len(started) == 1
    assert started[0][1].startswith("claude --append-system-prompt ")
    assert f" --resume {SID} " in started[0][1]
    assert started[0][1].endswith("continue'")
    saved = store.load(run_dir)
    assert saved is not None
    assert saved.stage == "term"
    assert any(e.get("type") == "activity" for e in seen)


def test_a_card_waiting_on_him_restates_its_ask(tmp_path: Path, started: list) -> None:
    run_dir = tmp_path / "a5f05d17-0"
    run_dir.mkdir()
    st = RunState("a5f05d17-0", "implement", session_id=SID, worktree=str(run_dir), last_tag="A")
    term_driver.TermDriver(_ctx(tmp_path, run_dir)[0], st, _item()).run()
    assert len(started) == 1
    assert "say again" in started[0][1]


def test_a_new_card_starts_fresh_from_its_note(tmp_path: Path, started: list) -> None:
    run_dir = tmp_path / "3443110d-0"
    run_dir.mkdir()
    term_driver.TermDriver(_ctx(tmp_path, run_dir)[0], RunState("3443110d-0", "implement"), _item()).run()
    assert len(started) == 1
    assert "--resume" not in started[0][1]
    assert "spread it" in (run_dir / host.PROMPT).read_text()


def test_the_old_headless_turn_ends_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    orphans.write(tmp_path, stem="manager-1", role="manager", host_pid=1, host_start="x")
    looks = iter([True, True, False])
    monkeypatch.setattr(cutover, "old_turn_runs", lambda _d: next(looks))
    slept: list[float] = []
    assert cutover.wait_old_turn(tmp_path, lambda: False, slept.append)
    assert slept == [cutover.POLL, cutover.POLL]
    assert orphans.read(tmp_path) is None  # its record is forgotten: the board follows tmux from now on


def test_a_cancel_while_waiting_stops_the_old_turn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                   started: list) -> None:  # fmt: skip
    stopped: list[Path] = []
    monkeypatch.setattr(cutover, "old_turn_runs", lambda _d: True)
    monkeypatch.setattr(cutover.adopt, "abandon", stopped.append)
    run_dir = tmp_path / "7ea3770e-0"
    run_dir.mkdir()
    st = RunState("7ea3770e-0", "implement", session_id=SID, worktree=str(run_dir))
    term_driver.TermDriver(_ctx(tmp_path, run_dir, cancelled=True)[0], st, _item()).run()
    assert stopped == [run_dir]
    assert started == []
    saved = store.load(run_dir)
    assert saved is not None
    assert saved.stage == "cancelled"


def test_a_dead_old_turn_does_not_run(tmp_path: Path) -> None:
    orphans.write(tmp_path, stem="manager-1", role="manager", host_pid=999_999_999, host_start="x")
    assert not cutover.old_turn_runs(tmp_path)
    assert not cutover.old_turn_runs(tmp_path / "none")



def test_an_umbrella_childs_turn_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    child = tmp_path / "children" / "7ea3770e-2"
    child.mkdir(parents=True)
    orphans.write(child, stem="implement-1", role="implement", host_pid=1, host_start="x")
    monkeypatch.setattr(orphans, "alive", lambda _pid, _start: True)
    assert cutover.old_turn_runs(tmp_path)  # a child's turn edits a worktree the resumed manager works in
    stopped: list[Path] = []
    monkeypatch.setattr(cutover.adopt, "abandon", stopped.append)
    assert not cutover.wait_old_turn(tmp_path, lambda: True)
    assert stopped == [tmp_path, child]
