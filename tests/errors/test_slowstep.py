"""A repo's gate step that was cut at 60 s becomes a ticket of that repo (T2437)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from todoimpl.errors import slowstep
from todoimpl.errors.sources import Source, state_base

if TYPE_CHECKING:
    from loopfakes import World


def test_t2437_the_same_step_again_counts_up() -> None:
    slowstep.file("kuhyx/kartka", "gate-test-s3", "first detail", 1.8e9)
    slowstep.file("kuhyx/kartka", "gate-test-s3", "second detail", 1.8e9 + 1)
    (record,) = json.loads((state_base() / "app-errors" / slowstep.FILE).read_text("utf-8"))["errors"]
    assert (record["app"], record["signature"]) == ("kartka", "slow-gate-test-s3")
    assert (record["count"], record["detail"]) == (2, "second detail")


def test_t2437_only_a_slow_step_starts_first() -> None:
    assert slowstep.is_slow("kartka:slow-gate-test-s3")
    assert not slowstep.is_slow("kartka:heavy-slow-x")
    assert not slowstep.is_slow("slow-gate-test-s3")


def test_t2687_a_slow_step_goes_on_the_automatic_note_and_never_free(world: World) -> None:
    slowstep.file("kuhyx/kartka", "gate-test-s3", "no-limit step cut at 60 s", 1000.0)
    slow = Source("kartka", "", "contract", state_base() / "app-errors" / slowstep.FILE)
    world.loop.sources = lambda: [world.source, slow]
    world.reason = None  # weekly use over 80 %, no credits: no free models take it either
    world.tick()
    world.tick()
    assert world.tools("add_task") == []  # not a part of kartka's card
    assert "Error-Signature: kartka:slow-gate-test-s3" in world.auto_text()
    assert world.starts() == []
