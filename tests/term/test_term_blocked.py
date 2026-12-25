"""A card's session that never starts working: trusted first, and reported when it still hangs (7d988c9f-0)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from todoimpl.board import actions
from todoimpl.board.needs import needs
from todoimpl.board.state import RunState
from todoimpl.board.status import Status, compute
from todoimpl.newtask.service import twin
from todoimpl.term import asking, deliver, host, status, trust

NOW = 1_797_000_000.0
DIALOG = """
 Accessing workspace:

 /home/kuhy/.cache/todoImplementer/7d988c9f-0/wt
────────────────────────────────────────
 ❯ No, exit
   Yes, I trust this folder and its repository

 enter to confirm · esc to cancel
"""


def _fresh(run_dir: Path, age: float) -> None:
    prompt = run_dir / status.PROMPT
    prompt.write_text("Make it", encoding="utf-8")
    os.utime(prompt, (NOW - age, NOW - age))


def test_a_session_with_no_hook_after_startup_is_blocked_with_what_its_pane_shows(tmp_path: Path) -> None:
    _fresh(tmp_path, status.STARTUP + 5)
    view = status.read(tmp_path, alive=True, now=NOW, screen=lambda: DIALOG)
    assert view.kind == "blocked"
    assert "Yes, I trust this folder" in view.text
    assert "────" not in view.text


def test_a_session_still_starting_is_working_and_its_pane_is_not_read(tmp_path: Path) -> None:
    _fresh(tmp_path, 2)
    read: list[int] = []
    view = status.read(tmp_path, alive=True, now=NOW, screen=lambda: read.append(1) or DIALOG)
    assert (view.kind, read) == ("working", [])


def test_a_session_whose_hook_ran_is_never_blocked(tmp_path: Path) -> None:
    _fresh(tmp_path, 600)
    (tmp_path / status.FILE).write_text(json.dumps({"session_id": "s1", "transcript": None}), encoding="utf-8")
    assert status.read(tmp_path, alive=True, now=NOW, screen=lambda: DIALOG).kind == "working"


def test_a_blocked_card_needs_him_and_says_why() -> None:
    run = RunState(task_id="7d988c9f-0", stage="term", extra={"term": {"kind": "blocked", "text": "❯ No, exit"}})
    card = SimpleNamespace(id="7d988c9f-0", title="x", body="", repo="kuhyx/x", status="todo", parts=())
    assert compute(card, run, live=False, limit_until=None) == Status.NEEDS_YOU
    assert "stuck at a prompt" in needs(run).text
    assert "No, exit" in needs(run).text
    assert needs(run).to_dict()["unseen"] is True  # no transcript holds it: the slim sheet shows it


UPDATE = "[oh-my-zsh] Would you like to update? [Y/n]"


def test_a5f05d17_a_shells_yes_or_no_has_buttons(tmp_path: Path) -> None:
    """kuhy, 2026-12-25: "i cant do anyhitng about it": the card said Open in terminal, on his phone."""
    _fresh(tmp_path, status.STARTUP + 5)
    view = status.read(tmp_path, alive=True, now=NOW, screen=lambda: f"{UPDATE} \n\n\n").as_dict()
    ask = asking.read(UPDATE)
    assert ask is not None
    assert (view["kind"], view["ask"], ask.allow, ask.deny) == ("blocked", ask.id, "y", "n")
    run = RunState(task_id="a5f05d17-0", stage="term", extra={"term": view})
    found = needs(run)
    assert (found.kind, found.unseen) == ("permission", True)
    assert UPDATE in found.text
    assert "Open in terminal" not in found.text
    offered = actions._needs_you(run, None, None, actions.Action("cancel", "Cancel"))  # noqa: SLF001
    assert [(a.id, a.value) for a in offered[:2]] == [("allow", ask.id), ("deny", ask.id)]


def test_a_message_is_refused_while_a_shell_asks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(host, "screen", lambda _card: UPDATE)
    monkeypatch.setattr(deliver, "_now", lambda *_a: pytest.fail("the shell would eat it"))
    with pytest.raises(RuntimeError, match="tap Allow or Deny"):
        deliver.deliver(RunState(task_id="a5f05d17-0", stage="term"), tmp_path, "a5f05d17-0", "hi")


def test_a_shells_question_that_was_answered_is_none() -> None:
    assert asking.read(f"{UPDATE} n\n[oh-my-zsh] You can update manually by running `omz update`") is None
    assert asking.read(f"{UPDATE}\n? for shortcuts") is None


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)  # noqa: S607


def test_trust_marks_the_repository_and_its_worktree_and_keeps_the_rest(tmp_path: Path) -> None:
    repo, wt, config = tmp_path / "repo", tmp_path / "wt", tmp_path / ".claude.json"
    repo.mkdir()
    _git("init", "-q", "-b", "main", cwd=repo)
    _git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x", cwd=repo)
    _git("worktree", "add", "-q", str(wt), "-b", "todo/x", cwd=repo)
    config.write_text(json.dumps({"numStartups": 3, "projects": {"/other": {"hasTrustDialogAccepted": True}}}))
    assert trust.ensure(wt, config) == [str(repo), str(wt)]
    data = json.loads(config.read_text())
    assert data["numStartups"] == 3
    assert data["projects"]["/other"] == {"hasTrustDialogAccepted": True}
    assert data["projects"][str(repo)] == {"hasTrustDialogAccepted": True}
    assert trust.ensure(wt, config) == []  # already trusted: the file is not written again


def test_trust_leaves_a_config_it_cannot_read_alone(tmp_path: Path) -> None:
    config = tmp_path / ".claude.json"
    config.write_text("{not json")
    assert trust.ensure(tmp_path, config) == []
    assert config.read_text() == "{not json"


def _note(note: str, title: str, body: str, status_: str = "todo") -> SimpleNamespace:
    item = SimpleNamespace(note_id=note + "-uuid")
    return SimpleNamespace(status=status_, parts=(), item=item, title=title, body=body)


TITLE = "parodia factory buildera - jeden zasób, z ktorego robisz rure"
BODY = "duzo statystyk parodii\ngeneralnie sama gra powinna trwac 5 sekund"


def test_a_new_note_repeating_an_open_one_is_its_twin() -> None:
    cards = [_note("c3b64c37", TITLE, BODY + "\ndone: krotka gra")]
    assert twin(cards, TITLE, BODY) == "c3b64c37"
    assert twin(cards, TITLE + " ", "  " + BODY.replace("\n", " ")) == "c3b64c37"


def test_a_different_body_a_done_note_or_a_short_title_is_no_twin() -> None:
    assert twin([_note("c3b64c37", TITLE, BODY)], TITLE, "something else entirely") is None
    assert twin([_note("c3b64c37", TITLE, BODY, "done")], TITLE, BODY) is None
    assert twin([_note("aaaaaaaa", "fix bug", "")], "fix bug", "") is None


def test_a_twin_part_of_a_repo_card_counts() -> None:
    part = SimpleNamespace(note_id="c3b64c37-uuid", title=TITLE, body=BODY)
    card = SimpleNamespace(status="todo", parts=(part,), item=None, title="parody-factory-builder", body="")
    assert twin([card], TITLE, BODY) == "c3b64c37"
