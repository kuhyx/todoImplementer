"""Auto-close end to end: a trusted done_check that turns green starts a `closing` run without a click."""

from __future__ import annotations

import json
import threading
from typing import TYPE_CHECKING

from autofakes import arm, poller
from runnerfakes import Env, FakeClient, make_repo, task
from schedfakes import CARD, state
from todoimpl.runner.scheduler import Scheduler

if TYPE_CHECKING:
    from pathlib import Path


def _world(world: Env, *turns: tuple[dict[str, object], ...]) -> tuple[Scheduler, FakeClient, Path]:
    repo = make_repo(world)
    marker = world.tmp / "marker"
    check = f"test -e {marker}"
    client = FakeClient({"abcd1234": task(done_check=check)})
    arm(world, check)
    for turn in turns:
        world.script("demo", *turn)
    assert repo.is_dir()
    return Scheduler(client, world.root, check_timeout=20), client, marker


def test_a_click_landing_mid_poll_wins_and_the_poll_starts_nothing(world: Env) -> None:
    sched, client, marker = _world(world)
    slow = f"sleep 0.4; test -e {marker}"
    client.tasks["abcd1234"] = task(done_check=slow)
    arm(world, slow)
    marker.touch()
    auto = poller(world, sched, client)
    ticking = threading.Thread(target=auto.tick)
    try:
        ticking.start()
        sched.start(CARD)
        ticking.join()
        assert state(world).auto_start is None
        cache = json.loads((world.root / "autocheck.json").read_text(encoding="utf-8"))
        assert CARD not in cache or cache[CARD]["reason"] == "passes, a run already exists"
    finally:
        sched.close()


def test_auto_start_refuses_unknown_items_corrupt_state_and_busy_cards(world: Env) -> None:
    sched, _client, _ = _world(world)
    try:
        assert not sched.auto_start("ffff0000-0", 1.0)
        (world.root / CARD).mkdir(parents=True)
        (world.root / CARD / "state.json").write_text("{", encoding="utf-8")
        assert not sched.auto_start(CARD, 1.0)
        (world.root / CARD / "state.json").unlink()
        with sched._cv:
            sched.enqueue(CARD)
            assert not sched.auto_start(CARD, 1.0)
            sched._queue.clear()
    finally:
        sched.close()
