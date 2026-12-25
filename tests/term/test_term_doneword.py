"""kuhy's "yes we are done" and done sessions on the board (term/doneword.py, term/doneclose.py, sessions/api.py)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from todoimpl.board import sessioncards
from todoimpl.board import state as store
from todoimpl.sessions import api, termsession
from todoimpl.sessions.parse import Session
from todoimpl.term import doneclose, doneword, status

HOOK = Path(status.__file__).parent / "hooks" / "ti_status.py"
NOW_NS = time.time_ns()


@pytest.mark.parametrize(
    "text", ["yes we are done", "Yes, we're done!", "  YES WE ARE DONE.  ", "yes, we are done"]
)
def test_the_words_count(text: str) -> None:
    assert doneword.said(text)


@pytest.mark.parametrize(
    "text", ["are we done?", "yes we are done, but fix the README", "we are done", None, ""]
)
def test_other_prompts_do_not(text: str | None) -> None:
    assert not doneword.said(text)


def test_the_hook_keeps_the_same_phrase_and_key() -> None:
    source = HOOK.read_text(encoding="utf-8")
    assert f'DONE_KEY = "{doneword.KEY}"' in source
    found = re.search(r'DONE = re\.compile\(r"(.+?)", re\.IGNORECASE\)', source)
    assert found is not None
    assert found.group(1) == doneword.PHRASE.pattern


def _hook(run_dir: Path, prompt: str) -> dict[str, object]:
    event = {"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": prompt}
    # no $TMUX: with it the hook wants the whole test run to sit under the card's tmux server (d378f404)
    env = {k: v for k, v in os.environ.items() if k != "TMUX"} | {"TODOIMPL_RUN_DIR": str(run_dir)}
    subprocess.run([sys.executable, str(HOOK)], input=json.dumps(event), text=True, env=env, check=True)
    return json.loads((run_dir / "term.json").read_text(encoding="utf-8"))


def test_the_hook_stamps_the_words_and_clears_them_on_any_other_prompt(tmp_path: Path) -> None:
    assert doneword.KEY in _hook(tmp_path, "Yes, we're done")
    assert doneclose.stamp(tmp_path) is not None
    assert doneword.KEY not in _hook(tmp_path, "one more thing")
    assert doneclose.stamp(tmp_path) is None


def _card(root: Path, card: str, stamp: float | None) -> None:
    run_dir = root / card
    run_dir.mkdir()
    store.save(run_dir, store.RunState(task_id=card, stage="term", assignee="claude", updated=1.0))
    (run_dir / "term.json").write_text(
        json.dumps({} if stamp is None else {doneword.KEY: stamp}), encoding="utf-8"
    )


def test_the_loop_closes_a_card_that_heard_the_words_once(tmp_path: Path) -> None:
    _card(tmp_path, "aaaaaaaa-0", 5.0)
    _card(tmp_path, "bbbbbbbb-0", None)
    closed: list[str] = []
    loop = doneclose.DoneWords(tmp_path, close=closed.append)
    assert loop.tick() == ["aaaaaaaa-0"]
    assert loop.tick() == []  # the same stamp is never tried twice
    assert closed == ["aaaaaaaa-0"]


def test_a_refused_close_is_logged_and_not_retried(tmp_path: Path) -> None:
    _card(tmp_path, "aaaaaaaa-0", 5.0)
    calls: list[str] = []

    def refuse(card: str) -> None:
        calls.append(card)
        raise RuntimeError("no")

    loop = doneclose.DoneWords(tmp_path, close=refuse)
    assert loop.tick() == []
    assert loop.tick() == []
    assert calls == ["aaaaaaaa-0"]


def _session(
    sid: str, *, status: str = "untagged", user: str = "go", title: str = "t", age_days: float = 0
) -> Session:
    return Session(
        id=sid, cwd="/home/kuhy/x", title=title, status=status, last_ts="2026-12-14T08:00:00.000Z",
        last_user=user, last_assistant="All pushed.", mtime_ns=NOW_NS - int(age_days * 86_400e9), path="/x",
        ended=True,
    )  # fmt: skip


def _ids(n: int) -> str:
    return f"{n:08d}-2222-4333-8444-555555555555"


def test_board_sessions_lists_open_and_recent_done_but_not_a_continued_link(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sessions = {
        s.id: s
        for s in (
            _session(_ids(1)),  # open
            _session(_ids(2), user="yes we are done"),  # his words
            _session(_ids(3), status="done"),  # tagged done, continued by 4
            _session(_ids(4), status="done", title=f"cont-auto-{_ids(3)}"),
            _session(_ids(5), status="done", age_days=30),  # too old
            _session(_ids(6)),  # marked done
        )
    }
    view = SimpleNamespace(sessions=sessions, rows={})
    monkeypatch.setattr(api, "_view", lambda **_: view)
    monkeypatch.setattr(api, "read_marks", lambda _p: {_ids(6): {"mark": "done", "at": 1}})
    shown, done, _ = api.board_sessions()
    assert [s.id for s in shown] == [_ids(1)]
    assert sorted(s.id for s in done) == [_ids(2), _ids(4), _ids(6)]


def test_a_done_session_card_sits_in_done(monkeypatch: pytest.MonkeyPatch) -> None:
    session = _session(_ids(7), status="done")
    monkeypatch.setattr(api, "board_sessions", lambda: ([], [session], api.Chains({session.id: session})))
    monkeypatch.setattr(termsession, "lives", dict)
    [card] = sessioncards.cards()
    assert (card["kind"], card["column"], card["current"]) == ("done", "done", "All pushed.")
    claim = replace(session, status="untagged")
    assert sessioncards.card(claim, None, api.Chains({claim.id: claim}))["column"] == "needs_you"
