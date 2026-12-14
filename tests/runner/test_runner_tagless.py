from runnerfakes import Env
from schedfakes import CARD, boot, state
from todoimpl.board import state as store
from todoimpl.board.state import RunState


def test_t1225_retry_of_a_failed_ship_goes_back_to_the_gate(world: Env) -> None:
    sched, _ = boot(world, done_check="true")
    run = RunState(task_id=CARD, stage="failed", error="push refused", extra={"failed_stage": "shipping"})
    store.save(world.root / CARD, run)
    try:
        sched.start(CARD)
        st = state(world)
        assert (st.stage, st.error) == ("gate", None)
        assert not world.calls()
    finally:
        sched.close()
