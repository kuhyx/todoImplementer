"""The open notes of one repo become one note by themselves (DOCS-repotask-migrate.md, "By itself").

kuhy, 2026-12-23: "notes that go to the same card should be merged in todo too". The board showed one card, the
todo app two notes: his own and the one Claude files into.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl.board import state as store
from todoimpl.errors import close
from todoimpl.repotask import automerge
from todoimpl.repotask.ids import repo_card_id
from todoimpl.runner.scheduler import RunnerError
from todoimpl.term import driver
from todoimpl.term import parts as term_parts

if TYPE_CHECKING:
    from pathlib import Path

    from fake_todo_mcp import FakeTodoMcp
    from fake_todo_store import FakeNote
    from repofakes import Rig, Tmux

TICKET = "Fix the crash.\nSeen: 1x, last 2026-12-23\nError-Signature: demo:crash"


class Clock:
    """A clock the test moves."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Loop:
    """The loop over the rig, one tick at a time, with the todo app's bodies always read fresh."""

    def __init__(self, rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(automerge, "BODY_TTL", 0.0)
        self.clock, self.wrote = Clock(), 0
        self.one = automerge.OneNote(rig.client, rig.sched, rig.world.root, wrote=self._wrote, clock=self.clock)

    def _wrote(self) -> None:
        self.wrote += 1

    def after(self, seconds: float) -> list[str]:
        self.clock.now += seconds
        return self.one.tick()

    def settle(self) -> list[str]:
        """See the notes once, then look again when they have been quiet long enough."""
        assert self.after(0) == []
        return self.after(automerge.QUIET + 1)


@pytest.fixture
def loop(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> Loop:
    return Loop(rig, monkeypatch)


def _note(fake: FakeTodoMcp, note8: str) -> FakeNote:
    return next(note for key, note in fake.store.notes.items() if key.startswith(note8))


def _pair(rig: Rig, repo: str) -> tuple[str, str]:
    """kuhy's note and Claude's, as the live board had them for three repos."""
    his = rig.note(repo, "Dark mode", "## Add a dark mode\nMake the page dark at night.")
    hers = rig.note(repo, "demo todos", f"## Crash\n{TICKET}\n\n## Slow\nIt is slow.", created_by="claude")
    return his, hers


def test_two_notes_of_a_repo_become_kuhys_one(rig: Rig, fake: FakeTodoMcp, loop: Loop) -> None:
    repo = rig.repo()
    his, hers = _pair(rig, repo)
    other = rig.note("kuhyx/other", "alone", "## x\ny")
    assert loop.settle() == [hers]
    kept, gone = _note(fake, his), _note(fake, hers)
    assert (gone.status, gone.evidence) == ("done", f"merged into {his}")
    assert kept.status == "todo"
    assert kept.text.startswith("demo todos\n")
    order = ["Dark mode", "## Add a dark mode", "## Crash", "## Slow"]
    assert sorted(order, key=kept.text.index) == order  # what he called it stays; his section keeps its index
    assert _note(fake, other).status == "todo"
    assert loop.wrote == 1
    rig.cache.refresh()
    assert len(rig.card(repo)["parts"]) == 3
    assert loop.after(automerge.QUIET + 1) == []  # nothing left to do


def test_a_note_kuhy_is_typing_in_waits_and_a_ticket_count_does_not_count(
    rig: Rig, fake: FakeTodoMcp, loop: Loop
) -> None:
    his, hers = _pair(rig, rig.repo())
    assert loop.after(0) == []
    _note(fake, his).text += "\nand the footer"
    _note(fake, hers).text = _note(fake, hers).text.replace("Seen: 1x", "Seen: 2x")
    assert loop.after(200) == []
    assert loop.after(200) == []  # 400 s since the first look, 200 s since he last typed
    assert loop.after(200) == [hers]
    assert "and the footer" in _note(fake, his).text
    assert "Seen: 2x" in _note(fake, his).text


def test_three_notes_fold_in_one_tick(rig: Rig, fake: FakeTodoMcp, loop: Loop) -> None:
    repo = rig.repo()
    his, hers = _pair(rig, repo)
    third = rig.note(repo, "Fix the footer", "It overlaps the list.")
    assert sorted(loop.settle()) == sorted([hers, third])
    text = _note(fake, his).text
    assert text.count("## Fix the footer\nIt overlaps the list.") == 1
    assert text.count("## Crash") == 1


def test_a_note_too_big_to_take_stays_by_itself(rig: Rig, fake: FakeTodoMcp, loop: Loop) -> None:
    repo = rig.repo()
    one = rig.note(repo, "One", "## a\n" + "x" * 9000)
    two = rig.note(repo, "Two", "## b\n" + "y" * 9000)
    assert loop.settle() == []
    assert {_note(fake, one).status, _note(fake, two).status} == {"todo"}


def test_kuhys_note_never_goes_into_one_claude_made(rig: Rig, fake: FakeTodoMcp, loop: Loop) -> None:
    repo = rig.repo()
    his = rig.note(repo, "One", "## a\n" + "x" * 9000, id="aaaa1111-0000")
    hers = rig.note(repo, "Two", "## b\n" + "y" * 9000, created_by="claude", id="bbbb2222-0000")
    late = rig.note(repo, "Three", "## c\n" + "z" * 5000, id="cccc3333-0000")
    small = rig.note(repo, "Four", "## d\n" + "w" * 2000, created_by="claude", id="dddd4444-0000")
    assert sorted(loop.settle()) == sorted([late, small])
    assert "## c" in _note(fake, his).text
    assert "## d" in _note(fake, hers).text  # his has no room left for it
    assert _note(fake, hers).status == "todo"


def test_a_prompt_with_labels_stays_one_part(rig: Rig, fake: FakeTodoMcp, loop: Loop) -> None:
    """A note whose `## ` lines are labels of one prompt moves as one part, not as one per label."""
    repo = rig.repo()
    his, _ = _pair(rig, repo)
    before = len(rig.card(repo)["parts"])
    prompt = "Rework the page.\n## what\nthe header\n## where\nindex.html"
    rig.note(repo, "Rework", prompt)
    now = len(rig.card(repo)["parts"]) - before
    assert len(loop.settle()) == 2
    rig.cache.refresh()
    assert len(rig.card(repo)["parts"]) == before + now
    assert "Rework the page." in _note(fake, his).text


def test_a_running_session_gets_nothing_typed_twice_and_closes_by_the_old_key(
    rig: Rig, fake: FakeTodoMcp, loop: Loop, tmux: Tmux
) -> None:
    repo = rig.repo()
    his, hers = _pair(rig, repo)
    card = repo_card_id(repo)
    rig.sched.start(card)
    rig.wait(card, {driver.STAGE})
    assert {f"{his}-0", f"{hers}-0", f"{hers}-1"} <= set(rig.state(card).extra[term_parts.SEEN])

    assert loop.settle() == [hers]
    rig.cache.refresh()
    with pytest.raises(RunnerError):  # Start: "nothing new", as before the fold
        rig.sched.start(card)
    assert tmux.typed == []
    assert len(tmux.started) == 1
    assert rig.state(card).extra[term_parts.MOVED] == {f"{hers}-0": f"{his}-1", f"{hers}-1": f"{his}-2"}

    lines = close.close(rig.client, rig.world.root, card, [f"{hers}-0"], head=lambda _repo: "f" * 40)
    assert any(line.startswith("closed") for line in lines), lines
    text = _note(fake, his).text
    assert "## [x] Crash" in text
    assert "## Slow" in text

    rig.note(repo, "Fix the footer", "It overlaps the list.")  # real new work still arrives, once
    rig.sched.start(card)
    ((_, typed),) = tmux.typed
    assert "Fix the footer" in typed
    assert "dark mode" not in typed.lower()


def test_keys_of_a_second_fold_follow_the_first(rig: Rig, tmp_path: Path) -> None:
    st = store.RunState(task_id="c-0", stage=driver.STAGE)
    st.extra[term_parts.SEEN] = ["aaaa1111-0"]
    term_parts.rekey(st, tmp_path, {"aaaa1111-0": "bbbb2222-3", "aaaa1111-1": "bbbb2222-4"})
    term_parts.rekey(st, tmp_path, {"bbbb2222-3": "cccc3333-1"})
    assert st.extra[term_parts.MOVED]["aaaa1111-0"] == "cccc3333-1"
    assert st.extra[term_parts.SEEN] == ["aaaa1111-0", "bbbb2222-3", "cccc3333-1"]  # -1 was never given
    assert close.renamed(tmp_path, "no-run") == {}
    assert rig.sched.foldable("no-run")
    rig.sched.rekey("no-run", {"a": "b"})  # a card without a run has nothing to learn
    assert store.load(rig.run_dir("no-run")) is None


def test_an_unreadable_run_is_neither_folded_nor_guessed_at(rig: Rig) -> None:
    folder = rig.run_dir("bad-0")
    folder.mkdir(parents=True)
    (folder / "state.json").write_text("{", encoding="utf-8")
    assert not rig.sched.foldable("bad-0")
    assert close.renamed(rig.world.root, "bad-0") == {}


def test_a_headless_run_at_work_keeps_its_notes_apart(rig: Rig, fake: FakeTodoMcp, loop: Loop) -> None:
    repo = rig.repo()
    _, hers = _pair(rig, repo)
    card = repo_card_id(repo)
    store.save(rig.run_dir(card), store.RunState(task_id=card, stage="implement"))
    assert loop.settle() == []
    assert _note(fake, hers).status == "todo"
    store.save(rig.run_dir(card), store.RunState(task_id=card, stage="failed"))
    assert loop.after(30) == [hers]


def test_a_source_edited_during_the_move_puts_the_target_back(
    rig: Rig, fake: FakeTodoMcp, loop: Loop, monkeypatch: pytest.MonkeyPatch
) -> None:
    his, hers = _pair(rig, rig.repo())
    before = _note(fake, his).text
    real = rig.client.update_task

    def typing(note8: str, **fields: str | None) -> object:
        done = real(note8, **fields)
        if "typed meanwhile" not in _note(fake, hers).text:
            _note(fake, hers).text += "\ntyped meanwhile"
        return done

    monkeypatch.setattr(rig.client, "update_task", typing)
    assert loop.settle() == []
    assert _note(fake, his).text == before
    assert _note(fake, hers).status == "todo"
    assert loop.after(automerge.INTERVAL) == []  # the next look sees the edit: quiet again first
    assert loop.after(automerge.QUIET - 1) == []
    assert loop.after(2) == [hers]
    assert _note(fake, his).text.count("typed meanwhile") == 1


def test_a_refusal_is_asked_again_after_a_growing_wait(rig: Rig, fake: FakeTodoMcp, loop: Loop) -> None:
    his, hers = _pair(rig, rig.repo())
    fake.force_text("close_task", "error: the todo app is down", is_error=True)
    assert loop.settle() == []
    assert _note(fake, hers).status == "todo"
    assert loop.after(30) == []  # before the wait is over nothing is asked
    fake.force_text("close_task", "error: still down", is_error=True)
    calls = len(fake.calls)
    assert loop.after(automerge.QUIET) == []
    assert len(fake.calls) > calls
    assert loop.after(automerge.FIRST_DELAY + 1) == []  # the second wait is twice the first
    assert loop.after(automerge.FIRST_DELAY) == [hers]
    assert _note(fake, his).text.count("## Crash") == 1  # nothing was added twice


def test_the_thread_folds_and_outlives_a_todo_app_that_is_down(
    rig: Rig, fake: FakeTodoMcp, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(automerge, "BODY_TTL", 0.0)
    monkeypatch.setattr(automerge, "QUIET", 0.0)
    _, hers = _pair(rig, rig.repo())
    fake.force_text("list_tasks", "error: starting", is_error=True)
    one = automerge.OneNote(rig.client, rig.sched, rig.world.root, interval=0.02)
    real, broken = one.tick, [ValueError("a bug")]

    def tick() -> list[str]:
        if broken and "gave no notes" in caplog.text:
            raise broken.pop()
        return real()

    monkeypatch.setattr(one, "tick", tick)
    one.start()
    try:
        rig.until(lambda: _note(fake, hers).status == "done")
    finally:
        one.stop()
    assert "the todo app gave no notes to fold" in caplog.text
    assert "folding a repo's notes failed" in caplog.text
