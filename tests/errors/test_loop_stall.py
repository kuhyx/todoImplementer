"""A stall ticket goes on the automatic note and waits for the usage gate like any ticket (T2687; was T2403).

Before T2687 a stall ticket started first and skipped the gate; kuhy (2026-12-08): every automatic task has
the LOWEST priority and runs after his own.
"""

from __future__ import annotations

import pytest
from errfakes import kartka_entry
from loopfakes import World, old_tick
from todoimpl.errors.sources import Source, state_base
from todoimpl.repotask.ids import repo_card_id
from todoimpl.stall import report, slowstep


def _with_stall(world: World) -> str:
    report.file("stall-memory", "card 587cf325-0 idle 2820 s: board slice memory pressure 94 %", 1000.0)
    stall = Source(report.APP, "", "contract", report.path())
    world.loop.sources = lambda: [world.source, stall]
    return repo_card_id(report.REPO)


def test_t2687_a_stall_ticket_waits_for_the_gate_on_the_automatic_note(world: World) -> None:
    board = _with_stall(world)
    world.reason = None  # weekly use over 80 %, no credits
    world.tick()
    world.tick()
    assert world.starts() == []
    assert f"Error-Signature: {report.APP}:stall-memory" in world.auto_text()
    world.reason = "weekly"
    world.tick()
    assert world.starts() == [("start", world.card, True)]
    assert world.card != board
    extra = world.sched.extras[0]
    assert extra is not None
    assert extra["app_error"]["reason"] == "weekly"


def test_a_stall_with_its_own_card_waits_for_the_gate_too(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """kuhy, 2026-12-24, on "a stall ticket with its own card still skips the cap": "how to fix thos limits"."""
    board = _with_stall(world)
    world.reason = None  # over the 80 % or the day's cap, no credits
    old_tick(world, monkeypatch)
    old_tick(world, monkeypatch)
    assert world.starts() == []
    assert f"Error-Signature: {report.APP}:stall-memory" in world.note_text()
    world.reason = "weekly"
    old_tick(world, monkeypatch)
    assert world.starts() == [("start", board, True)]


def test_t2687_a_stall_and_an_app_report_are_one_card(world: World) -> None:
    world.entries(kartka_entry())
    _with_stall(world)
    world.tick()
    world.tick()
    assert [start[1] for start in world.starts()] == [world.card]
    assert world.auto_text().count("Error-Signature: ") == 2


def test_t2687_a_slow_step_goes_on_the_automatic_note_and_never_free(world: World) -> None:
    slowstep.file("kuhyx/kartka", "gate-test-s3", "card x quiet 70 s: gate step over 60 s", 1000.0)
    stall = Source("kartka", "", "contract", state_base() / "app-errors" / slowstep.FILE)
    world.loop.sources = lambda: [world.source, stall]
    world.reason = None  # weekly use over 80 %, no credits: no free models take it either
    world.tick()
    world.tick()
    assert world.tools("add_task") == []  # not a part of kartka's card
    assert "Error-Signature: kartka:slow-gate-test-s3" in world.auto_text()
    assert world.starts() == []
