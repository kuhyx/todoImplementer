"""A restart mid-Ship: kuhy's click survives it, whichever point it cut (T1988)."""

from runnerfakes import Env, Notes
from todoimpl.board import state as store
from todoimpl.runner import recovery
from todoimpl.runner.restart import MAX_RESUMES


def test_t2510_a_ship_cut_more_than_twice_rests_on_the_ladder_and_never_needs_kuhy(world: Env) -> None:
    for left in (0, MAX_RESUMES - 1, MAX_RESUMES):
        name = f"card{left}-0"
        store.save(
            world.root / name, store.RunState(task_id=name, stage="shipping", extra={"ship_resumes": left})
        )
    assert recovery.interrupted(world.root, Notes()) == [
        "card0-0",
        f"card{MAX_RESUMES - 1}-0",
        f"card{MAX_RESUMES}-0",
    ]
    resting_ship = store.load(world.root / f"card{MAX_RESUMES}-0")
    assert resting_ship is not None
    assert (resting_ship.stage, resting_ship.error) == ("paused_retry", None)
    assert resting_ship.extra["resume_stage"] == "shipping"
    assert (resting_ship.resume_at or 0) > 0
    assert f"{MAX_RESUMES + 1} restarts" in resting_ship.extra["retry_reason"]
    resting = store.load(world.root / "card0-0")
    assert resting is not None
    assert resting.extra["ship_resumes"] == 1
