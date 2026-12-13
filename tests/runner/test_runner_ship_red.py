"""T2008: checks that go red after Ship's rebase send the session a bounded fix turn before kuhy is paged."""

from pathlib import Path
from typing import Any

from runnerfakes import Env
from schedfakes import CARD, IMPL, LIVE_OK, PLAN, boot, reply, wait_stage
from todoimpl.board.needs import needs
from todoimpl.board.state import RunState
from todoimpl.runner import shipstage
from todoimpl.runner.shipfix import MAX_SHIP_FIXES
from todoimpl.umbrella import bounce

FIX = reply("could not fix it\n\nD: done")


def _check(marker: Path) -> str:
    return f"test -f {marker} || {{ echo marker-missing; false; }}"


def _fixed(marker: Path) -> tuple[dict[str, Any], ...]:
    return ({"_fake": "write", "path": str(marker), "text": "ok\n"}, *reply("fixed it\n\nD: done"))


def test_t2008_checks_red_after_the_rebase_go_to_a_fix_turn_and_ship_again(world: Env) -> None:
    marker = world.tmp / "green"
    marker.write_text("ok\n", encoding="utf-8")
    sched, client = boot(world, PLAN, IMPL, LIVE_OK, _fixed(marker), done_check=_check(marker))
    try:
        sched.start(CARD)
        wait_stage(world, sched, "gate")
        marker.unlink()  # what the rebase brought in: the checks are red on the rebased tree
        sched.ship(CARD)
        st = wait_stage(world, sched, "shipped")
        prompt = world.calls()[-1]["prompt"]
        assert "Checks went red after the rebase on origin/main: done_check" in prompt
        assert "marker-missing" in prompt
        assert "fix them yourself" in prompt.lower()
        assert st.extra["ship_fixes"] == 1
        assert len(client.closed) == 1
    finally:
        sched.close()


def test_t2679_a_check_red_once_after_the_rebase_reruns_and_ships_with_no_fix_turn(world: Env) -> None:
    marker = world.tmp / "green"
    marker.write_text("ok\n", encoding="utf-8")
    flaky = f"test -f {marker} || {{ touch {marker}; echo flaked; false; }}"
    sched, client = boot(world, PLAN, IMPL, LIVE_OK, done_check=flaky)
    try:
        sched.start(CARD)
        wait_stage(world, sched, "gate")
        marker.unlink()  # red on the first run after the rebase, green on the rerun: a flake
        sched.ship(CARD)
        st = wait_stage(world, sched, "shipped")
        assert len(world.calls()) == 3  # plan, implement, live check: no fix turn
        assert "ship_fixes" not in st.extra
        assert len(client.closed) == 1
    finally:
        sched.close()


def test_t2008_after_the_bound_kuhy_gets_the_card_with_the_red_checks(world: Env) -> None:
    marker = world.tmp / "green"
    marker.write_text("ok\n", encoding="utf-8")
    sched, client = boot(world, PLAN, IMPL, LIVE_OK, FIX, FIX, done_check=_check(marker))
    try:
        sched.start(CARD)
        wait_stage(world, sched, "gate")
        marker.unlink()
        sched.ship(CARD)
        st = wait_stage(world, sched, "failed", turns=3)
        assert (st.error or "").startswith("Checks went red after the rebase on origin/main: done_check")
        assert len(world.calls()) == 5  # plan, implement, live check, two fix turns
        assert needs(st).kind == "run_failed"
        assert client.closed == []
    finally:
        sched.close()


def test_t2687_a_timeout_red_after_the_rebase_tells_the_fix_turn_a_rerun_is_no_fix(world: Env) -> None:
    """Live (60efce36-16): a chunk over its cap under load; both fix turns said "load only" and changed nothing."""
    marker = world.tmp / "green"
    marker.write_text("ok\n", encoding="utf-8")
    slow = f"test -f {marker} || {{ echo 'chunk 3 timed out'; false; }}"
    sched, _client = boot(world, PLAN, IMPL, LIVE_OK, _fixed(marker), done_check=slow)
    try:
        sched.start(CARD)
        wait_stage(world, sched, "gate")
        marker.unlink()
        sched.ship(CARD)
        wait_stage(world, sched, "shipped")
        prompt = world.calls()[-1]["prompt"]
        assert "A check or test that timed out is red, and the fix is yours" in prompt
        assert "chunk 3 timed out" in prompt
    finally:
        sched.close()


def test_t2687_a_child_gets_the_child_bound_and_owns_old_red_after_the_rebase() -> None:
    st = RunState(task_id="abcd1234-3", stage="shipping")
    st.extra["umbrella_round"] = 4
    assert bounce.check_cap(st, MAX_SHIP_FIXES) == bounce.MAX_CHILD_CHECK_FIXES
    brief = shipstage.red_brief(st, "== pre-commit (exit 1)\nall good but slow")
    assert brief.startswith(bounce.OWN_RED)
    assert shipstage.SLOW_RED not in brief
    assert shipstage.red_brief(RunState(task_id="abcd1234-0", stage="shipping"), "x timed out").startswith(
        shipstage.SLOW_RED
    )
