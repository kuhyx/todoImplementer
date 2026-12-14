"""A part added after a repo card's session started goes into that session (DOCS-term.md, "New parts").

Live risk this closes: the board's +, a moved session or a ticket landed a part on a card whose terminal
session already ran. Start refused, the old "start when Ship completes" flag never fired (a terminal card
never ships), so the part sat unseen, and Done then closed it with the rest.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from todoimpl.board import state as store
from todoimpl.repotask import files
from todoimpl.repotask.ids import repo_card_id
from todoimpl.runner.scheduler import RunnerError
from todoimpl.term import driver, host, keys
from todoimpl.term import parts as term_parts

if TYPE_CHECKING:
    from pathlib import Path

    from repofakes import Rig


class Tmux:
    """A fake tmux: the sessions started and the text typed into them."""

    def __init__(self) -> None:
        self.started: list[str] = []
        self.typed: list[tuple[str, str]] = []
        self.live: set[str] = set()

    def start(self, card: str, _cwd: Path, _run_dir: Path, line: str) -> None:
        self.started.append(line)
        self.live.add(card)


@pytest.fixture
def tmux(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> Tmux:
    fake = Tmux()
    monkeypatch.setattr(host, "start", fake.start)
    monkeypatch.setattr(host, "alive", lambda card: card in fake.live)
    monkeypatch.setattr(keys, "send", lambda card, text: fake.typed.append((card, text)))
    rig.world.root.mkdir(parents=True, exist_ok=True)
    (rig.world.root / driver.SWITCH).touch()
    return fake


def _started(rig: Rig, repo: str) -> str:
    card = repo_card_id(repo)
    rig.sched.start(card)
    rig.wait(card, {driver.STAGE})
    return card


def _keys(rig: Rig, card: str) -> list[str]:
    seen = rig.state(card).extra[term_parts.SEEN]
    assert isinstance(seen, list)
    return seen


def test_a_new_part_is_typed_into_the_running_session_once(rig: Rig, tmux: Tmux) -> None:
    repo = rig.repo()
    rig.note(repo, "Add a dark mode", "Make the page dark at night.")
    card = _started(rig, repo)
    assert len(tmux.started) == 1
    first = _keys(rig, card)
    assert len(first) == 1

    rig.note(repo, "Fix the footer", "The footer overlaps the list.")
    rig.sched.start(card)  # the + path presses Start on the repo's card

    assert len(tmux.started) == 1  # no second session
    ((typed_card, text),) = tmux.typed
    assert typed_card == card
    assert text.startswith(term_parts.HEAD)
    assert "Fix the footer" in text
    assert "The footer overlaps the list." in text
    assert "dark mode" not in text  # the session has that part already
    assert len(_keys(rig, card)) == 2
    assert rig.state(card).stage == driver.STAGE

    with pytest.raises(RunnerError) as refused:  # nothing new: Start says so, as before
        rig.sched.start(card)
    assert refused.value.code == "conflict"
    assert len(tmux.typed) == 1


def test_an_ended_session_resumes_with_the_new_part(rig: Rig, tmux: Tmux) -> None:
    repo = rig.repo()
    rig.note(repo, "Add a dark mode", "x")
    card = _started(rig, repo)
    tmux.live.clear()  # claude quit; the hook had written its session id
    (rig.run_dir(card) / "term.json").write_text(json.dumps({"session_id": "s1"}), encoding="utf-8")

    rig.note(repo, "Fix the footer", "y")
    rig.sched.start(card)

    assert tmux.typed == []
    assert tmux.started[-1].startswith("claude --resume s1 ")
    assert "Fix the footer" in tmux.started[-1]


def test_a_card_started_before_the_record_falls_back_to_its_last_drive(rig: Rig, tmux: Tmux) -> None:
    repo = rig.repo()
    rig.note(repo, "Add a dark mode", "x")
    card = _started(rig, repo)
    st = rig.state(card)
    st.extra.pop(term_parts.SEEN)
    store.save(rig.run_dir(card), st)
    assert len(files.known(rig.run_dir(card))) == 1  # the drive's parts.json

    rig.note(repo, "Fix the footer", "y")
    rig.sched.start(card)

    ((_, text),) = tmux.typed
    assert "Fix the footer" in text
    assert "dark mode" not in text
    assert len(_keys(rig, card)) == 2  # the last drive's parts and the one sent now
    with pytest.raises(RunnerError):
        rig.sched.start(card)  # neither is sent again
    assert len(tmux.typed) == 1
