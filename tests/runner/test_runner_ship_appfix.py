"""App-error runs: ship and deploy themselves, mark the ledger, wait for the phone when it is away."""

from runnerfakes import Env, FakeClient, task
from schedfakes import CARD, boot, state
from todoimpl.board import state as store
from todoimpl.board.state import RunState
from todoimpl.errors import ledger
from todoimpl.runner import appfix
from todoimpl.runner.phone_sched import PhoneEngine

WAIT = {"since": 1.0, "tries": 1}
MARK = {"app_error": {"reason": "weekly", "keys": ["demo:aaa"], "at": 1.0}}


def test_t2022_a_card_that_no_longer_waits_is_not_restarted(world: Env) -> None:
    sched, _ = boot(world)
    try:
        assert sched.phone_update_start(CARD) is False  # no run at all
        store.save(world.root / CARD, RunState(task_id=CARD, stage="failed"))
        assert sched.phone_update_start(CARD) is False  # failed, but not for the phone
    finally:
        sched.close()


def test_a_new_cycle_forgets_the_error_mark_and_the_phone_tries(world: Env) -> None:
    sched, _ = boot(world)
    try:
        extra = {**MARK, "phone_tries": 3}
        store.save(world.root / CARD, RunState(task_id=CARD, stage="cancelled", extra=extra))
        sched.start(CARD)
        assert not {"app_error", "phone_tries"} & set(state(world).extra)
    finally:
        sched.close()


def test_a_start_can_mark_the_run(world: Env) -> None:
    sched, _ = boot(world)
    try:
        sched.start(CARD, extra=MARK)
        assert state(world).extra["app_error"] == MARK["app_error"]
    finally:
        sched.close()


def test_the_bare_phone_engine_cannot_start_a_ship(world: Env) -> None:
    engine = PhoneEngine(FakeClient({"abcd1234": task()}), world.root, 1.0, lambda: 1.0)
    try:
        assert engine.phone_update_start(CARD) is False
        assert engine.phone_updates() == []
    finally:
        engine.close()


def test_a_shipped_part_without_a_signature_marks_nothing(world: Env) -> None:
    item = FakeClient({"abcd1234": task(body="a plain part")}).item("abcd1234")
    appfix.shipped(world.root, world.root / CARD, item, "abc", 1.0)
    assert ledger.load(world.root) == {}


def test_a_waiting_card_whose_note_is_gone_is_not_restarted(world: Env) -> None:
    sched, _ = boot(world)
    try:
        gone = RunState(task_id="zzzz9999-0", stage="failed", extra={"phone_update": WAIT})
        store.save(world.root / "zzzz9999-0", gone)
        assert sched.phone_update_start("zzzz9999-0") is False
    finally:
        sched.close()
