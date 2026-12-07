"""[T2678] A Ship with no ticked part runs two more implement turns, then rests with a Retry that works."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from repofakes import IMPL, LIVE, PLAN, Rig
from schedfakes import reply
from test_flow import seed
from todoimpl.repotask import files
from todoimpl.runner import partproof, scheduler
from todoimpl.runner.files import NeedsYouError, write_json
from todoimpl.umbrella import revive

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState


def _rest(rig: Rig, card: str) -> RunState:
    """Drive a card whose turns tick nothing to the Ship that finds no ticked part, and past its nudges."""
    rig.script(card, PLAN, IMPL, reply("one\n\nD: done"), reply("two\n\nD: done"), LIVE)
    rig.script(card, reply("no\n\nD: done"), LIVE, reply("no again\n\nD: done"), LIVE)
    rig.sched.start(card, auto_ship=True)
    return rig.wait(card, {"failed"})


def test_t2678_the_counter_resets_on_start_and_retry_and_a_revived_child() -> None:
    assert "implement_nudges" in scheduler.COUNTERS
    assert "implement_nudges" in scheduler.RESET
    assert "implement_nudges" in revive.COUNTERS


def test_t2678_two_extra_implement_turns_in_the_same_session_then_a_rest_a_retry_can_end(rig: Rig) -> None:
    _, card, _, _ = seed(rig)
    failed = _rest(rig, card)
    assert failed.extra["implement_nudges"] == partproof.MAX_IMPLEMENT_NUDGES == 2
    nudged = [c for c in rig.world.calls() if "No part is ticked;" in str(c["prompt"])]
    assert len(nudged) == 2
    assert "[" in str(nudged[0]["prompt"])
    assert "alpha" in str(nudged[0]["prompt"])
    assert "tick command" not in str(nudged[0]["prompt"])
    assert str(failed.error).startswith("No part is ticked: [")
    assert str(failed.error).endswith("are still open. Retry runs another implement turn.")
    assert "tick the finished parts" not in str(failed.error)
    assert (failed.extra["failed_stage"], failed.extra["resume_stage"]) == ("implement", "implement")


def test_t2678_retry_after_the_rest_runs_an_implement_turn_with_a_fresh_budget(rig: Rig) -> None:
    _, card, _, _ = seed(rig)
    _rest(rig, card)
    session = rig.state(card).sessions["implement"]["session_id"]
    before = len(rig.world.calls())
    rig.script(card, reply("still nothing\n\nD: done"), LIVE)
    rig.sched.start(card)
    rig.until(lambda: len(rig.world.calls()) > before)
    first = rig.world.calls()[before]
    assert "No part is ticked;" in str(first["prompt"])  # the existing session gets the brief
    assert first["resume"] == session  # not a fresh session
    assert rig.state(card).extra.get("implement_nudges", 0) <= 1  # a fresh budget, not the spent one


def _driver(
    tmp_path: Path, *, done: tuple[str, ...] = (), tag: str | None = "D", used: int = 0
) -> SimpleNamespace:
    """Return a stub Driver: two actionable parts, `done` ticked, the run's last tag and used nudges."""
    write_json(tmp_path / files.DONE, {"done": list(done), "steps": {}})
    parts = [SimpleNamespace(key=k, title=t, actionable=True) for k, t in (("a-0", "alpha"), ("b-0", "beta"))]
    state = SimpleNamespace(extra={"implement_nudges": used} if used else {}, last_tag=tag)
    return SimpleNamespace(
        item=SimpleNamespace(parts=parts),
        state=state,
        ctx=SimpleNamespace(run_dir=tmp_path),
        activity=lambda _t: None,
    )


def test_t2678_every_route_into_ship_with_nothing_ticked_gets_a_nudge_naming_the_open_parts(
    tmp_path: Path,
) -> None:
    d = _driver(tmp_path)
    assert partproof.owed(d, "") == "implement"  # type: ignore[arg-type]
    assert d.state.extra["implement_nudges"] == 1
    assert d.state.extra["nudge"].endswith("Open: [a-0] alpha; [b-0] beta")
    assert (
        "(runner) No part is ticked; finish and tick, or say with `A:` what stops you."
        in d.state.extra["nudge"]
    )


def test_t2678_a_killed_turns_retry_counts_against_the_same_two_nudges(tmp_path: Path) -> None:
    d = _driver(tmp_path, used=1)  # one nudge went before the kill
    assert partproof.owed(d, "") == "implement"  # type: ignore[arg-type]
    with pytest.raises(NeedsYouError) as rest:
        partproof.owed(d, "")  # type: ignore[arg-type]
    assert (rest.value.stage, d.state.extra["implement_nudges"]) == ("implement", 2)
    assert rest.value.text == (
        "No part is ticked: [a-0] alpha, [b-0] beta are still open. Retry runs another implement turn."
    )


def test_t2678_a_turn_that_asked_or_ticked_is_not_nudged(tmp_path: Path) -> None:
    asked = _driver(tmp_path, tag="A")
    with pytest.raises(NeedsYouError):
        partproof.owed(asked, "")  # type: ignore[arg-type]
    assert "implement_nudges" not in asked.state.extra
    ticked = _driver(tmp_path, done=("a-0",))
    ticked.item.parts = ticked.item.parts[:1]
    assert partproof.owed(ticked, "- [x] C1 [a-0]: ran it -> saw it") is None  # type: ignore[arg-type]
    assert "implement_nudges" not in ticked.state.extra


def test_t2678_the_retry_brief_is_handed_to_the_implement_turn_once(tmp_path: Path) -> None:
    d = _driver(tmp_path, used=2)
    with pytest.raises(NeedsYouError):
        partproof.owed(d, "")  # type: ignore[arg-type]
    d.state.extra.pop("implement_nudges")  # Retry's RESET
    partproof.resumed(d)  # type: ignore[arg-type]
    assert d.state.extra["nudge"].startswith("(runner) No part is ticked;")
    assert partproof.RETRY_BRIEF not in d.state.extra
