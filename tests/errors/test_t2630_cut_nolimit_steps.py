"""T2630: a no-limit step the runner cut at 60 s (`slow-nolimit-<step>`) joins the one free note too.

Live (2026-11-29): after the fold, three old "Fix nolimit.red ..." umbrellas stayed on the board, each holding
one open `slow-nolimit-*` child (leetcode-guard coverage, signal-bot bump-commit, todoimplementer gate): the
fold took only `nolimit-*` reds, so they never emptied and never closed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from errfakes import kartka_entry
from test_t2623_loop_files_reds import _loop
from test_t2623_one_nolimit_note import RED, Card, Creator, ItemRef, Retire, as_card, the_one, ticket
from todoimpl.board.state import RunState, run_dir, save
from todoimpl.errors import marks, onenote
from todoimpl.runner import freeok
from todoimpl.todo_mcp.client import TodoClient

if TYPE_CHECKING:
    from pathlib import Path

    from fake_todo_mcp import FakeTodoMcp
    from loopfakes import World

CUT = "leetcode-guard:slow-nolimit-coverage"


@pytest.fixture(autouse=True)
def _public(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every repo here is public: a private repo's red never goes on the one note (T2633)."""
    monkeypatch.setattr(freeok, "public", lambda _repo: True)


def test_t2630_a_cut_no_limit_step_is_a_no_limit_finding() -> None:
    assert marks.nolimit_key(CUT)
    assert marks.nolimit_only(ticket(CUT))
    assert marks.free_ok(ticket(CUT))
    assert not marks.nolimit_key("todoimplementer:slow-gate")  # a stalled card's slow gate step stays a stall
    assert not marks.nolimit_key("kartka:slow-nolimit")  # only the prefix with its step


def test_t2630_an_old_umbrella_left_with_a_cut_step_folds_and_closes(
    fake: FakeTodoMcp, tmp_path: Path
) -> None:
    client, create, retire = TodoClient(fake.url, fake.token), Creator(fake), Retire()
    old = "\n".join(
        [
            "Umbrella: per-repo",
            "- [x] kuhyx/alpha (aaaa1111)",
            "- [ ] kuhyx/leetcode-guard (bbbb2222)",
            "## kuhyx/alpha (aaaa1111)",
            ticket(RED),
            "## kuhyx/leetcode-guard (bbbb2222)",
            ticket(CUT, "kuhyx/leetcode-guard"),
        ]
    )
    umb = fake.seed(None, "Fix nolimit.red no-limit runner findings", old)
    save(run_dir(tmp_path, f"{umb[:8]}-0"), RunState(task_id=f"{umb[:8]}-0", stage="shipped"))
    card = Card(f"{umb[:8]}-0", "todo", old, None, ItemRef(umb[:8]))
    ports = onenote.Ports(retire=retire, create=create)
    assert onenote.fold(tmp_path, [as_card(card)], client, ports) == 1
    (one,) = the_one(fake)
    assert onenote.held(one.partition("\n\n")[2]) == {CUT}
    assert fake.store.notes[umb].status == "done"


def test_t2630_the_loop_files_a_cut_step_on_the_one_note_and_starts_it_free(
    world: World, fake: FakeTodoMcp
) -> None:
    world.reason = None  # the plan is out: only the free route may start it
    world.entries(kartka_entry("slow-nolimit-coverage"))
    made: list[str] = []
    loop = _loop(world, fake, made, free=True)
    for _ in range(3):
        world.rig.backend.cache.refresh(fresh=True)
        loop.tick()
    assert world.tools("add_task") == []  # no repo part, no card of its own
    (one,) = made
    assert world.starts() == [("start", f"{one[:8]}-0", True)]
    assert world.sched.extras[0]["app_error"]["reason"] == "free"  # type: ignore[index]  # not a Claude stall


def test_t2630_a_cut_step_never_starts_the_one_note_past_the_gate(world: World, fake: FakeTodoMcp) -> None:
    world.reason = None
    world.entries(kartka_entry("slow-nolimit-coverage"))
    loop = _loop(world, fake, [], free=False)
    for _ in range(3):
        world.rig.backend.cache.refresh(fresh=True)
        loop.tick()
    assert world.starts() == []
