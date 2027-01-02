"""A part written in the todo app reaches the card's running session by itself (DOCS-term.md, "New parts").

Live, 2026-12-23 (21b9c44a-0): two asks stood on their cards as "working"; no session had been told of them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl import service
from todoimpl.board import state as store
from todoimpl.repotask import autosend, files
from todoimpl.repotask.ids import repo_card_id
from todoimpl.runner.files import write_json
from todoimpl.term import driver, inputbox
from todoimpl.term import parts as term_parts

if TYPE_CHECKING:
    from fake_todo_mcp import FakeTodoMcp
    from repofakes import Rig, Tmux

RULE = "\x1b[38;5;244m────────\x1b[39m"
FOOT = "  [Opus 5.6] ~/x\n  bypass permissions on"


class Loop:
    """The loop over the rig on a clock the test moves; the session's kind and input box are set by hand."""

    def __init__(self, rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
        self.rig, self.now, self.box = rig, 1000.0, True
        monkeypatch.setattr(inputbox, "ready", lambda _card: self.box)
        monkeypatch.setattr(service, "BODY_TTL", 0.0)  # the board reads each note's text on every refresh
        self.loop = autosend.NewParts(
            rig.sched, rig.world.root, lambda: rig.cache.snapshot().tasks, clock=lambda: self.now
        )

    def after(self, seconds: float) -> dict[str, list[str]]:
        self.now += seconds
        self.rig.cache.refresh()
        return self.loop.tick()

    def kind(self, card: str, kind: str) -> None:
        st = self.rig.state(card)
        st.extra["term"] = {"kind": kind}
        store.save(self.rig.run_dir(card), st)


@pytest.fixture
def loop(rig: Rig, tmux: Tmux, monkeypatch: pytest.MonkeyPatch) -> Loop:
    assert not tmux.typed
    return Loop(rig, monkeypatch)


def _started(rig: Rig, loop: Loop) -> tuple[str, str]:
    repo = rig.repo()
    note = rig.note(repo, "demo todos", "## Dark mode\nMake it dark.")
    card = repo_card_id(repo)
    rig.sched.start(card)
    rig.wait(card, {driver.STAGE})
    loop.kind(card, "working")
    return card, note


def _write(fake: FakeTodoMcp, note8: str, old: str, new: str) -> None:
    note = next(n for key, n in fake.store.notes.items() if key.startswith(note8))
    assert old in note.text
    note.text = note.text.replace(old, new)


def test_a_part_from_the_todo_app_is_sent_once_when_quiet(
    rig: Rig, tmux: Tmux, fake: FakeTodoMcp, loop: Loop
) -> None:
    card, note = _started(rig, loop)
    assert loop.after(autosend.QUIET + 1) == {}  # nothing new
    _write(fake, note, "Make it dark.", "Make it dark.\n\n## Footer\nIt over")
    assert loop.after(0) == {}
    _write(fake, note, "It over", "It overlaps the list.")  # he types on: the wait starts again
    assert loop.after(autosend.QUIET - 1) == {}
    assert loop.after(autosend.QUIET - 1) == {}
    states = {p["id"]: (p["state"], p["edit"]["enabled"]) for p in rig.card("kuhyx/demo")["parts"]}
    assert states == {f"{note}-0": ("working", False), f"{note}-1": ("todo", True)}
    assert loop.after(2) == {card: [f"{note}-1"]}
    ((to, text),) = tmux.typed
    assert to == card
    assert "It overlaps the list." in text
    assert "Dark mode" not in text
    assert loop.after(autosend.QUIET + 1) == {}
    assert len(tmux.typed) == 1


def test_an_unsent_part_stays_editable_when_the_given_one_is_ticked(
    rig: Rig, fake: FakeTodoMcp, loop: Loop
) -> None:
    card, note = _started(rig, loop)
    _write(fake, note, "Make it dark.", "Make it dark.\n\n## Footer\nIt overlaps.")
    loop.after(0)
    write_json(rig.run_dir(card) / files.DONE, {"done": [f"{note}-0"]})
    parts = {p["id"]: (p["state"], p["edit"]["enabled"]) for p in rig.card("kuhyx/demo")["parts"]}
    assert parts == {f"{note}-0": ("built", False), f"{note}-1": ("todo", True)}


def test_a_part_put_first_is_the_one_sent(rig: Rig, tmux: Tmux, fake: FakeTodoMcp, loop: Loop) -> None:
    card, note = _started(rig, loop)
    _write(fake, note, "## Dark mode", "## Footer\nIt overlaps.\n\n## Dark mode")
    loop.after(0)
    assert loop.after(autosend.QUIET) == {card: [f"{note}-0"]}  # its key was the old part's
    assert "Footer" in tmux.typed[0][1]
    assert "Dark mode" not in tmux.typed[0][1]
    assert loop.after(autosend.QUIET + 1) == {}


def test_a_session_from_before_the_texts_were_kept_gets_them(
    rig: Rig, tmux: Tmux, fake: FakeTodoMcp, loop: Loop
) -> None:
    card, note = _started(rig, loop)
    st = rig.state(card)
    st.extra.pop(term_parts.TEXTS)
    store.save(rig.run_dir(card), st)
    loop.after(0)
    _write(fake, note, "## Dark mode", "## Footer\nIt overlaps.\n\n## Dark mode")
    loop.after(0)
    assert loop.after(autosend.QUIET) == {card: [f"{note}-0"]}
    assert "Dark mode" not in tmux.typed[0][1]


def test_a_part_written_after_a_deleted_one_is_sent(
    rig: Rig, tmux: Tmux, fake: FakeTodoMcp, loop: Loop
) -> None:
    repo = rig.repo()
    note = rig.note(repo, "demo todos", "## Dark mode\nMake it dark.\n\n## Font\nBigger.")
    card = repo_card_id(repo)
    rig.sched.start(card)
    rig.wait(card, {driver.STAGE})
    loop.kind(card, "working")
    _write(fake, note, "## Dark mode\nMake it dark.\n\n## Font\nBigger.", "## Font\nBigger.\n\n## Footer\nIt overlaps.")
    loop.after(0)
    assert loop.after(autosend.QUIET) == {card: [f"{note}-1"]}  # a key the session was given for the font
    assert "Font" not in tmux.typed[0][1]


def test_an_error_ticket_waits_for_start(rig: Rig, tmux: Tmux, fake: FakeTodoMcp, loop: Loop) -> None:
    card, note = _started(rig, loop)
    ticket = "## Crash\nFix it.\nError-Signature: demo:crash"
    _write(fake, note, "Make it dark.", f"Make it dark.\n\n{ticket}")
    loop.after(0)
    assert loop.after(autosend.QUIET) == {}  # its own loop starts it, behind the usage gate
    _write(fake, note, "## Crash", "## Footer\nIt overlaps.\n\n## Crash")
    loop.after(0)
    assert loop.after(autosend.QUIET) == {card: [f"{note}-1"]}
    assert "Crash" not in tmux.typed[0][1]
    rig.sched.start(card)  # it was not marked as given
    assert "Crash" in tmux.typed[1][1]
    assert "Footer" not in tmux.typed[1][1]


@pytest.mark.parametrize("kind", ["permission", "blocked", "limit", "lost", "ended"])
def test_a_session_that_takes_no_typing_gets_it_later(
    rig: Rig, tmux: Tmux, fake: FakeTodoMcp, loop: Loop, kind: str
) -> None:
    card, note = _started(rig, loop)
    _write(fake, note, "Make it dark.", "Make it dark.\n\n## Footer\nIt overlaps.")
    loop.after(0)
    loop.kind(card, kind)
    assert loop.after(autosend.QUIET) == {}
    loop.kind(card, "finished")
    loop.box = False  # a draft of his, or a dialog
    assert loop.after(30) == {}
    assert tmux.typed == []
    loop.box = True
    assert loop.after(30) == {card: [f"{note}-1"]}


@pytest.mark.parametrize(
    ("line", "empty"),
    [
        ("\x1b[38;5;248m❯\u00a0\x1b[39m", True),
        ("\x1b[39m❯\u00a0\x1b[2mmake it quiet too\x1b[0m", True),  # Claude Code's grey suggestion
        ("\x1b[39m❯\u00a0my draft", False),
        ("\x1b[39m❯\u00a0\n  its second line", False),
        ("❯ 1. Yes, I trust this folder\n  2. No", False),
    ],
)
def test_the_input_box_is_empty_only_without_words_of_his(line: str, *, empty: bool) -> None:
    assert (inputbox.draft(f"❯ an old prompt\n● done\n{RULE}\n{line}\n{RULE}\n{FOOT}") == "") is empty


def test_a_pane_without_an_input_box_is_not_empty() -> None:
    assert inputbox.draft("") is None
    assert inputbox.draft("Do you want to proceed?\n❯ 1. Yes\n  2. No") is None
