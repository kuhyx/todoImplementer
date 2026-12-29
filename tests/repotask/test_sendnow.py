"""A task sent from the board's form reaches the card's open session at once (DOCS-term.md, "New parts").

Live, 2026-12-29 (21b9c44a-0): kuhy sent two tasks to a repo whose card had a session. One waited 8.5 minutes,
the other was answered as started while its session knew nothing; he looked for them and found neither.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from test_autosend import Loop, _started, _write
from todoimpl.http.routes import Router
from todoimpl.http.static import StaticSite
from todoimpl.repotask import autosend, quiet
from todoimpl.term import deliver, inputbox

if TYPE_CHECKING:
    from fake_todo_mcp import FakeTodoMcp
    from repofakes import Rig, Tmux

FOOTER = "Make it dark.\n\n## Footer\nIt overlaps."


@pytest.fixture
def loop(rig: Rig, tmux: Tmux, monkeypatch: pytest.MonkeyPatch) -> Loop:
    assert not tmux.typed
    return Loop(rig, monkeypatch)


def _again(rig: Rig, loop: Loop) -> None:
    """Restart the board: a new loop over the same folder."""
    loop.loop = autosend.NewParts(
        rig.sched, rig.world.root, lambda: rig.cache.snapshot().tasks, clock=lambda: loop.now
    )


@pytest.mark.parametrize("kind", ["working", "finished", "needs"])
def test_the_form_s_part_is_typed_at_once_and_once(
    rig: Rig, tmux: Tmux, fake: FakeTodoMcp, loop: Loop, kind: str
) -> None:
    card, note = _started(rig, loop)
    loop.kind(card, kind)
    _write(fake, note, "Make it dark.", FOOTER)
    assert rig.sched.send_now(card, "Footer") is True
    ((to, text),) = tmux.typed
    assert to == card
    assert "It overlaps." in text
    assert "Dark mode" not in text
    assert rig.sched.send_now(card, "Footer") is True  # a second tap: it has it
    loop.after(0)
    assert loop.after(autosend.QUIET) == {}
    assert len(tmux.typed) == 1


def test_a_part_he_still_types_in_the_todo_app_stays_out(
    rig: Rig, tmux: Tmux, fake: FakeTodoMcp, loop: Loop
) -> None:
    card, note = _started(rig, loop)
    _write(fake, note, "Make it dark.", "Make it dark.\n\n## Font\nBigg\n\n## Footer\nIt overlaps.")
    loop.after(0)
    assert rig.sched.send_now(card, "Footer") is True
    assert "Bigg" not in tmux.typed[0][1]
    assert loop.after(autosend.QUIET) == {card: [f"{note}-1"]}
    assert "Footer" not in tmux.typed[1][1]


def test_a_dialog_or_a_draft_holds_it_only_until_it_is_gone(
    rig: Rig, tmux: Tmux, fake: FakeTodoMcp, loop: Loop
) -> None:
    card, note = _started(rig, loop)
    _write(fake, note, "Make it dark.", FOOTER)
    loop.box = False
    assert rig.sched.send_now(card, "Footer") is False
    assert tmux.typed == []
    _again(rig, loop)
    loop.box = True
    assert loop.after(0) == {card: [f"{note}-1"]}  # no 5 minutes on top


def test_a_card_busy_with_a_click_gets_it_right_after(
    rig: Rig, tmux: Tmux, fake: FakeTodoMcp, loop: Loop, monkeypatch: pytest.MonkeyPatch
) -> None:
    card, note = _started(rig, loop)
    _write(fake, note, "Make it dark.", FOOTER)
    with monkeypatch.context() as click:
        click.setattr(rig.sched, "busy", lambda _card: True)
        assert rig.sched.send_now(card, "Footer") is False
    assert not tmux.typed
    assert loop.after(0)  # no 5 minutes
    assert len(tmux.typed) == 1


def test_a_refused_paste_is_tried_again(
    rig: Rig, tmux: Tmux, fake: FakeTodoMcp, loop: Loop, monkeypatch: pytest.MonkeyPatch
) -> None:
    card, note = _started(rig, loop)
    _write(fake, note, "Make it dark.", FOOTER)

    def refuse(*_: object) -> None:
        raise RuntimeError(deliver.SHELL_ASKS)

    with monkeypatch.context() as patch:
        patch.setattr(deliver, "deliver", refuse)
        assert rig.sched.send_now(card, "Footer") is False
    assert tmux.typed == []
    assert loop.after(0) == {card: [f"{note}-1"]}


def test_a_session_he_quit_resumes_with_it(
    rig: Rig, fake: FakeTodoMcp, loop: Loop, monkeypatch: pytest.MonkeyPatch
) -> None:
    card, note = _started(rig, loop)
    sent: list[str] = []
    monkeypatch.setattr(deliver, "deliver", lambda _st, _dir, _card, text: sent.append(text))
    monkeypatch.setattr(inputbox, "ready", lambda _card: False)  # it has no input box
    loop.kind(card, "ended")
    _write(fake, note, "Make it dark.", FOOTER)
    assert rig.sched.send_now(card, "Footer") is True
    assert "It overlaps." in sent[0]


def test_a_card_without_a_terminal_session_needs_start(rig: Rig, tmux: Tmux) -> None:
    assert rig.sched.send_now("abcd1234-0", "Footer") is None
    assert tmux.typed == []


def test_a_restart_of_the_board_does_not_begin_the_wait_anew(rig: Rig, fake: FakeTodoMcp, loop: Loop) -> None:
    card, note = _started(rig, loop)
    _write(fake, note, "Make it dark.", FOOTER)
    loop.after(0)
    assert loop.after(autosend.QUIET - 60) == {}
    _again(rig, loop)
    assert loop.after(61) == {card: [f"{note}-1"]}


def test_a_part_pressed_while_the_loop_looks_stays_pressed(rig: Rig) -> None:
    root = rig.world.root
    before = quiet.load(root)
    quiet.press(root, "abcd1234-0", ["f00d"])
    quiet.keep(root, before, {("abcd1234-0", "beef"): 5.0})
    assert quiet.load(root) == {("abcd1234-0", "beef"): 5.0, ("abcd1234-0", "f00d"): 0.0}
    quiet.keep(root, quiet.load(root), {})  # sent, so the loop no longer sees it
    assert quiet.load(root) == {}
    (root / quiet.FILE).write_text("[1", encoding="utf-8")
    assert quiet.load(root) == {}


@pytest.mark.parametrize("kind", ["working", "finished"])
def test_the_form_s_start_reaches_a_card_that_shows_no_start(
    rig: Rig, tmux: Tmux, fake: FakeTodoMcp, loop: Loop, kind: str
) -> None:
    card, note = _started(rig, loop)
    loop.kind(card, kind)
    router = Router(rig.backend, StaticSite(rig.world.root, "t", "b"), token="t", origins=(), build="b")
    _write(fake, note, "Make it dark.", FOOTER)
    loop.box = False
    assert router.start_card(card, "Footer").status == 409
    assert tmux.typed == []  # and it says so: "started" was true with nothing sent
    loop.box = True
    assert router.start_card(card, "Footer").status == 200
    assert len(tmux.typed) == 1
