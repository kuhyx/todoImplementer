import time

from phonefakes import READY, SERIAL, adb_calls, fake_adb
from runnerfakes import Env
from schedfakes import boot, state, wait
from todoimpl.board import state as store
from todoimpl.board.state import RunState
from todoimpl.runner.phone_sched import PhoneWatcher


def waiting_run(world: Env, card: str, **extra: object) -> RunState:
    """Save a run resting on a phone wait, as a drive that ended `A: phone:` leaves it."""
    st = RunState(task_id=card, stage="implement", last_tag="A", extra={"waiting_phone": READY, **extra})
    store.save(world.root / card, st)
    return st


def test_t1534_adb_is_not_forked_while_no_run_waits(world: Env) -> None:
    adb = fake_adb(world, f"{SERIAL} device")
    sched, _ = boot(world)
    try:
        store.save(world.root / "idle0000-0", RunState(task_id="idle0000-0", stage="gate", last_tag="D"))
        (world.root / "broken-0").mkdir()
        (world.root / "broken-0" / "state.json").write_text("{", encoding="utf-8")
        assert PhoneWatcher(sched).tick() is False
        assert adb_calls(adb) == []
    finally:
        sched.close()


def test_t1535_every_waiting_card_is_requeued_when_the_phone_shows(world: Env) -> None:
    fake_adb(world, f"{SERIAL} device")
    sched, _ = boot(world)
    try:
        waiting_run(world, "aaaa0001-0")
        waiting_run(world, "aaaa0002-0")
        assert sched.phone_waiting() == ["aaaa0001-0", "aaaa0002-0"]
        assert PhoneWatcher(sched).tick() is True
        wait(lambda: sched.phone_waiting() == [])
        assert {state(world, c).last_tag for c in ("aaaa0001-0", "aaaa0002-0")} != {"A"}
    finally:
        sched.close()


def test_t1536_only_a_resting_phone_wait_can_be_attached(world: Env) -> None:
    sched, _ = boot(world)
    try:
        waiting_run(world, "bbbb0001-0")
        store.save(
            world.root / "bbbb0002-0",
            RunState(task_id="bbbb0002-0", stage="cancelled", last_tag="A", extra={"waiting_phone": READY}),
        )
        store.save(
            world.root / "bbbb0003-0",
            RunState(task_id="bbbb0003-0", stage="implement", last_tag="D", extra={"waiting_phone": READY}),
        )
        assert sched.phone_waiting() == ["bbbb0001-0"]
        assert sched.phone_attached("bbbb0002-0") is False
        assert sched.phone_attached("bbbb0003-0") is False
        assert sched.phone_attached("nope0000-0") is False
        with sched._cv:
            sched._queue.append("bbbb0001-0")
        assert sched.phone_attached("bbbb0001-0") is False
    finally:
        sched.close()


def test_a_failing_tick_does_not_kill_the_watcher(world: Env) -> None:
    sched, _ = boot(world)
    try:
        watcher = PhoneWatcher(sched, interval=0.02)

        def boom() -> bool:
            raise RuntimeError("tick")

        watcher.tick = boom  # type: ignore[method-assign]
        watcher.start()
        time.sleep(0.2)
        assert watcher.is_alive()
        watcher.stop()
        watcher.join(timeout=2)
        assert not watcher.is_alive()
    finally:
        sched.close()


def test_idle_engine_has_no_watcher(world: Env) -> None:
    sched, _ = boot(world)
    try:
        assert sched.watcher is None
    finally:
        sched.close()
