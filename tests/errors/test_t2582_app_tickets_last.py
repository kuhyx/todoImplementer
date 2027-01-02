"""T2582: other apps' error tickets have the lowest priority and start by themselves only on an idle board.

kartka's card full of tickets started on its own while kuhy's cards waited. Now a card of only other apps'
reports starts by itself only when no other card is running or queued, its ticket is filed `low` (so it never
raises the priority kuhy gave the note), and the board's own tickets keep going first.

Since T2687 every ticket is a child of the one automatic note (`world.card`), all of them `low`.
"""

from __future__ import annotations

from errfakes import kartka_entry, write_kartka
from loopfakes import World
from todoimpl.board.state import RunState, run_dir, save
from todoimpl.errors import slowstep
from todoimpl.errors.sources import Source, state_base
from todoimpl.repotask import lane
from todoimpl.umbrella import note


def _busy(world: World, card: str, stage: str, error: str | None = None, last_tag: str | None = None) -> None:
    run = RunState(task_id=card, stage=stage, error=error, last_tag=last_tag)
    save(run_dir(world.rig.root, card), run)


def test_t2582_an_app_ticket_waits_while_another_card_runs(world: World) -> None:
    world.entries(kartka_entry())
    _busy(world, "abcd1234-0", "implement")
    world.tick()
    assert world.starts() == []
    _busy(world, "abcd1234-0", "shipped")
    world.tick()
    assert [c[1] for c in world.starts()] == [world.card]


def test_t2582_queued_and_paused_runs_count_needs_you_and_rest_do_not(world: World) -> None:
    world.entries(kartka_entry())
    for stage in ("paused_limit", "paused_retry", "plan", "gate"):
        _busy(world, "abcd1234-0", stage)
        world.tick()
    assert world.starts() == []
    _busy(world, "abcd1234-0", "implement", error="needs kuhy")
    world.tick()
    assert len(world.starts()) == 1


def test_t2582_a_run_waiting_on_kuhys_question_is_not_busy(world: World) -> None:
    world.entries(kartka_entry())
    _busy(world, "abcd1234-0", "implement", last_tag="Q")
    world.tick()
    world.tick()
    assert len(world.starts()) == 1


def test_t2687_two_apps_reports_are_one_card(world: World) -> None:
    world.entries(kartka_entry("aaa"))
    other = Source("tutor", "kuhyx/tutor", "kartka", world.tmp / "tutor.json")
    write_kartka(other.path, kartka_entry("ccc"))
    world.loop.sources = lambda: [world.source, other]
    world.tick()
    world.tick()
    assert [c[1] for c in world.starts()] == [world.card]
    assert {k.repo for k in note.children(world.auto_text())} == {"kuhyx/kartka", "kuhyx/tutor"}


def test_t2687_every_ticket_is_low_whatever_the_note_says(world: World) -> None:
    world.entries(kartka_entry())
    world.tick()
    (kid,) = note.children(world.auto_text())
    assert lane.priority("high", kid.text) == lane.LOWEST
    assert lane.priority("high", "kuhy's own words") == "high"


def test_t2582_a_board_ticket_starts_while_other_cards_run(world: World) -> None:
    slowstep.file("kuhyx/todoImplementer", "gate-test-s3", "cut at 60 s", 1000.0)
    path = state_base() / "app-errors" / slowstep.FILE
    world.loop.sources = lambda: [Source("todoimplementer", "", "contract", path)]
    _busy(world, "abcd1234-0", "implement")
    world.tick()
    world.tick()
    assert [c[1] for c in world.starts()] == [world.card]
