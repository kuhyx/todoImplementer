"""T2623: the errors loop files a no-limit red on the one note, never as a repo part (since T2687: the automatic note)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from errfakes import kartka_entry
from todoimpl.errors import onenote
from todoimpl.errors.loop import ErrorLoop
from todoimpl.runner import freeok
from todoimpl.todo_mcp.client import TodoClient
from todoimpl.umbrella import note

if TYPE_CHECKING:
    from fake_todo_mcp import FakeTodoMcp
    from loopfakes import World


@pytest.fixture(autouse=True)
def _public(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every repo here is public: a private repo's red never goes on the one note (T2633)."""
    monkeypatch.setattr(freeok, "public", lambda _repo: True)


def _loop(world: World, fake: FakeTodoMcp, made: list[str], *, free: bool) -> ErrorLoop:
    def create(text: str) -> str:
        head, _, body = text.partition("\n")
        made.append(fake.seed(None, head.removeprefix("# "), body))
        return made[-1]

    return ErrorLoop(
        world.rig.root,
        cards=lambda: world.rig.backend.cache.snapshot().tasks,
        tasks=TodoClient(fake.url, fake.token),
        creator=world.rig.backend.new_task_service,  # type: ignore[arg-type]
        starter=world.rig.scheduler,
        gate=world.gate,
        sources=lambda: [world.source],
        clock=lambda: world.now,
        reds=onenote.Ports(create=create),
        free=lambda _body: free,
    )


def test_t2687_reds_go_on_one_note_and_it_waits_for_the_gate(world: World, fake: FakeTodoMcp) -> None:
    world.reason = None  # the plan is out: nothing starts, the free models take nothing (T2687)
    world.entries(kartka_entry("nolimit-0a1b2c3d4e"), kartka_entry("nolimit-9f8e7d6c5b"))
    made: list[str] = []
    loop = _loop(world, fake, made, free=True)
    loop.tick()
    assert world.tools("add_task") == []  # no repo part, no "Fix kartka: nolimit.red" card
    (one,) = made
    (kid,) = note.children(fake.store.notes[one].text.partition("\n\n")[2])  # one issue: one child (T2570)
    assert kid.repo == "kuhyx/kartka"
    assert {e["state"] for e in world.ledger().values()} == {"ticket"}
    for _ in range(2):  # the board's cache refreshes on its own thread; the loop only reads it
        world.rig.backend.cache.refresh(fresh=True)
        loop.tick()
    assert made == [one]  # the same note grows, never a second
    assert world.starts() == []
    world.reason = "weekly"
    world.rig.backend.cache.refresh(fresh=True)
    loop.tick()
    assert world.starts() == [("start", f"{one[:8]}-0", True)]


def test_t2623_the_one_note_waits_for_the_gate_when_free_models_cannot_take_it(
    world: World, fake: FakeTodoMcp
) -> None:
    world.reason = None
    world.entries(kartka_entry("nolimit-0a1b2c3d4e"))
    loop = _loop(world, fake, [], free=False)
    for _ in range(3):
        world.rig.backend.cache.refresh(fresh=True)
        loop.tick()
    assert world.starts() == []
