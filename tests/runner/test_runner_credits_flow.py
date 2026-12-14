"""Credit turns end to end: the fake SDK plays the fake claude under the real turn host and scheduler."""

import time
from collections.abc import Callable
from datetime import date

import pytest
from creditfakes import enable_credits
from runnerfakes import Env
from schedfakes import CARD, PLAN, boot, state
from todoimpl.apikey import cache
from todoimpl.apikey.keystatus import KeyStatus
from todoimpl.credits import marks, setting
from todoimpl.runner import limits


def limit_on(world: Env) -> None:
    limits.write_until(world.root, time.time() + 3600)


def off(_world: Env, _mp: pytest.MonkeyPatch) -> None:
    setting.set_enabled(value=False)


def bad_key(_world: Env, _mp: pytest.MonkeyPatch) -> None:
    cache.put(KeyStatus("expired", date(2026, 11, 1), "expired on 2026-11-01"))


def no_sdk(_world: Env, mp: pytest.MonkeyPatch) -> None:
    mp.delenv("TODOIMPL_SDK_PYTHON")


def exhausted(world: Env, _mp: pytest.MonkeyPatch) -> None:
    marks.mark_exhausted(world.root, time.time() + 3600, "Credit balance is too low")


@pytest.mark.parametrize("hold", [off, bad_key, no_sdk, exhausted])
def test_t1850_fallback_is_only_chosen_when_every_condition_holds(
    world: Env, monkeypatch: pytest.MonkeyPatch, hold: Callable[[Env, pytest.MonkeyPatch], None]
) -> None:
    enable_credits(monkeypatch)
    limit_on(world)
    hold(world, monkeypatch)
    sched, _ = boot(world, PLAN, done_check="true")
    try:
        sched.start(CARD)
        time.sleep(0.8)  # the queue holds the card: the limit is active and the credits cannot take over
        assert world.calls() == []
        assert sched.running() == set()
        assert state(world).stage == "plan"
    finally:
        sched.close()
