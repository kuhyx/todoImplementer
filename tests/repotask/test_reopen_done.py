"""A message to a card in Done resumes its session (kuhy, 2026-12-24, 21b9c44a-0).

"I would like to be able to sned a new prompt to already finsihed session".
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from todoimpl.board.state import RunState, save
from todoimpl.http.backend import BackendError
from todoimpl.repotask.ids import repo_card_id
from todoimpl.runner import reap, worktree
from todoimpl.service.notedone import NoteDoneWatcher
from todoimpl.term import doneword, host

if TYPE_CHECKING:
    from repofakes import Rig

SID = "943e399f-f9ca-40f8-9a42-411d9432e032"


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Path, str]]:
    """Record each tmux start as (card, folder, claude line); the sessions of Done cards are ended."""
    calls: list[tuple[str, Path, str]] = []
    monkeypatch.setattr(host, "alive", lambda _card: False)
    monkeypatch.setattr(host, "kill", lambda _card: None)
    monkeypatch.setattr(host, "start", lambda card, cwd, _run, line: calls.append((card, cwd, line)))
    return calls


def _done(rig: Rig, card: str, tmp_path: Path, **state: Any) -> None:
    """Put `card` in Done with a session whose transcript is on disk."""
    transcript = tmp_path / f"{SID}.jsonl"
    transcript.write_text("{}\n", encoding="utf-8")
    term = {"kind": "finished", "text": "all done", "session_id": SID, "transcript": str(transcript)}
    seen = {"session_id": SID, "transcript": str(transcript), doneword.KEY: 5.0}
    rig.run_dir(card).mkdir(parents=True, exist_ok=True)
    # before the state: the Scheduler's own watch reads term.json as soon as the card is at stage `term`
    (rig.run_dir(card) / "term.json").write_text(json.dumps(seen), encoding="utf-8")
    save(rig.run_dir(card), RunState(task_id=card, stage="term", extra={"term": term}, **state))
    rig.backend.done_manually(card)
    reap.settle(card)
    rig.cache.refresh()


def _shown(rig: Rig, card: str) -> dict[str, Any]:
    rig.cache.refresh()
    return next(c for c in rig.backend.board()["tasks"] if c["id"] == card)


def _ids(shown: dict[str, Any]) -> set[str]:
    return {a["id"] for a in shown["actions"]}


def _status(rig: Rig, note8: str) -> str:
    return next(n.status for k, n in rig.fake.store.notes.items() if k.startswith(note8))


def test_a_message_opens_a_done_card_and_resumes_its_session(rig: Rig, tmp_path: Path, started: list) -> None:
    note = rig.note(None, "add a wireguard peer")
    card = f"{note}-0"
    _done(rig, card, tmp_path)
    before = _shown(rig, card)
    assert (before["status"], _ids(before)) == ("done_manually", {"send"})
    rig.backend.send(card, "and now the laptop")
    ((who, cwd, line),) = started
    assert (who, cwd) == (card, rig.run_dir(card))
    assert f"--resume {SID}" in line
    assert "and now the laptop" in line
    after = _shown(rig, card)
    assert (after["column"], after["stage"]) == ("needs_you", "term")  # the watch reads the session next
    assert {"send", "cancel", "done-manually"} <= _ids(after)
    assert "wont" not in _ids(after)
    assert _status(rig, note) == "done"  # the note stays closed
    assert doneword.KEY not in json.loads((rig.run_dir(card) / "term.json").read_text(encoding="utf-8"))


def test_the_note_done_watcher_leaves_an_opened_card(rig: Rig, tmp_path: Path, started: list) -> None:
    card = f"{rig.note(None, 'a note')}-0"
    _done(rig, card, tmp_path)
    rig.backend.send(card, "more")
    assert len(started) == 1
    rig.cache.refresh()
    watcher = NoteDoneWatcher(rig.cache, rig.client, rig.sched, rig.world.root)
    watcher.tick()
    assert rig.state(card).stage == "term"
    assert NoteDoneWatcher._leaves(rig.state(card))


@pytest.mark.parametrize("click", ["done_manually", "cancel"])
def test_done_and_cancel_rest_an_opened_card_again(
    rig: Rig, tmp_path: Path, started: list, click: str
) -> None:
    note = rig.note(None, "a note")
    card = f"{note}-0"
    _done(rig, card, tmp_path)
    rig.backend.send(card, "more")
    rig.cache.refresh()
    getattr(rig.backend, click)(card)
    reap.settle(card)
    assert _status(rig, note) == "done"  # Cancel does not turn his finished note into an abandoned one
    assert (_shown(rig, card)["status"], "reopened" in rig.state(card).extra) == ("done_manually", False)
    rig.backend.send(card, "once more")
    assert [line.count("once more") for _, _, line in started] == [0, 1]


def test_a_repo_card_gets_its_worktree_back(
    rig: Rig, tmp_path: Path, started: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = rig.repo()
    rig.note(repo, "a note", "x")
    card = repo_card_id(repo)
    wt = worktree.add(worktree.repo_dir(repo), rig.world.root, card).path
    _done(rig, card, tmp_path, repo=repo, worktree=str(wt))
    shutil.rmtree(wt, ignore_errors=True)  # the cleanup may have freed it already

    def refuse(*_a: object, **_k: object) -> None:
        msg = "no network"
        raise worktree.GitError(msg)

    with monkeypatch.context() as broken:
        broken.setattr(worktree, "attach", refuse)
        with pytest.raises(BackendError, match="no network"):
            rig.backend.send(card, "more")
    assert (rig.state(card).stage, started) == ("done_manually", [])  # refused: it stays in Done
    rig.backend.send(card, "more")
    assert (started[0][1], (wt / ".git").exists()) == (wt, True)
    assert _shown(rig, card)["stage"] == "term"


def test_a_model_note_opens_a_done_card_on_that_model(rig: Rig, tmp_path: Path, started: list) -> None:
    card = f"{rig.note(None, 'a note')}-0"
    _done(rig, card, tmp_path)
    rig.sched.set_model(card, "claude-opus-5-6", "again")
    assert "claude-opus-5-6" in started[0][2]
    assert rig.state(card).stage == "term"


def test_a_done_card_without_its_session_offers_no_send(rig: Rig, tmp_path: Path, started: list) -> None:
    card = f"{rig.note(None, 'a note')}-0"
    _done(rig, card, tmp_path)
    (tmp_path / f"{SID}.jsonl").unlink()
    assert _ids(_shown(rig, card)) == set()
    with pytest.raises(BackendError, match="nothing to send to"):
        rig.backend.send(card, "more")
    assert started == []
