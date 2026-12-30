"""Nodes are written only on change, rev only moves forward, the board seam sees each change."""

import asyncio
import json
import logging
from typing import Any

import pytest
from httpfakes import FakeBackend
from relayfakes import ROOT, phone
from rtdb_relay.tests._fake_rtdb import FakeRtdb
from todoimpl.http.reply import Reply, json_reply
from todoimpl.http.routes import Router
from todoimpl.relay import publisher as publisher_mod
from todoimpl.relay import worker
from todoimpl.relay.publisher import Publisher
from todoimpl.relay.status import STUCK


class StopLoopError(Exception):
    pass


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def test_start_keeps_counters_and_writes_meta(fake: FakeRtdb) -> None:
    fake.set(f"{ROOT}/rev", {"board": 5, "usage": True, "sessions": -1, "merges": 2})

    async def go() -> dict[str, int]:
        db = fake.rtdb()
        pub = Publisher(db, {})
        await pub.start()
        await db.aclose()
        return pub.rev

    assert run(go()) == {"board": 5, "usage": 0, "sessions": 0, "merges": 2}
    assert fake.get(f"{ROOT}/meta") == {"min_client": 1, "schema": 1}


def test_publish_only_on_change_and_the_board_seam(fake: FakeRtdb, caplog: pytest.LogCaptureFixture) -> None:
    board = {"tasks": [1]}
    seen: list[tuple[Any, Any]] = []

    async def on_board(old: Any, new: Any) -> None:
        seen.append((old, new))

    def broken() -> Reply:
        raise OSError("disk")

    async def go() -> list[bool]:
        db = fake.rtdb()
        pub = Publisher(db, {"board": lambda: json_reply(board), "usage": broken}, on_board=on_board)
        out = [await pub.publish("board"), await pub.publish("board")]
        board["tasks"] = [2]
        out += [
            await pub.publish("board"),
            await pub.publish("usage"),
        ]
        await pub.refresh_all()
        await db.aclose()
        return out

    with caplog.at_level(logging.WARNING, logger="todoimpl.relay"):
        assert run(go()) == [True, False, True, False]
    assert phone(fake, "board") == {"tasks": [2]}
    assert fake.get(f"{ROOT}/rev/board") == 2
    assert seen[:2] == [(None, {"tasks": [1]}), ({"tasks": [1]}, {"tasks": [2]})]
    assert "cannot read usage" in caplog.text


def reads_until(fake: FakeRtdb, end: float, touches: tuple[float, ...] = ()) -> list[float]:
    """Run the publisher on a fake clock until `end`, a phone asking at each of `touches`; the board's reads."""
    clock = [0.0]
    reads: list[float] = []
    left = list(touches)

    def board() -> Reply:
        reads.append(clock[0])
        return json_reply({"n": len(reads)})

    async def go() -> None:
        db = fake.rtdb()

        async def sleep(seconds: float) -> None:
            clock[0] += seconds
            if clock[0] > end:
                raise StopLoopError
            if left and clock[0] >= left[0]:
                left.pop(0)
                pub.touch()

        pub = Publisher(db, {"board": board}, sleep=sleep, clock=lambda: clock[0])
        with pytest.raises(StopLoopError):
            await pub.run()
        await db.aclose()

    run(go())
    return reads


def test_run_is_slow_with_no_phone_and_fast_from_its_first_request(fake: FakeRtdb) -> None:
    assert reads_until(fake, 12.1, touches=(9.5,)) == [0.0, 4.0, 8.0, 9.5, 10.5, 11.5]


def test_run_slows_down_once_the_phone_is_gone(fake: FakeRtdb, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(publisher_mod, "WATCHED_S", 3.0)
    assert reads_until(fake, 12.1, touches=(0.25,)) == [0.0, 1.0, 2.0, 3.0, 7.0, 11.0]


def test_sources_read_the_router(router: Router, backend: FakeBackend) -> None:
    found = worker.sources(router)
    assert set(found) == {"board", "usage", "sessions", "merges"}
    assert json.loads(found["board"]().body) == backend.board_data


def test_the_nodes_no_notification_needs_wait_for_a_phone(fake: FakeRtdb) -> None:
    del fake
    assert publisher_mod.IDLE_INTERVALS["board"] < 10
    assert min(publisher_mod.IDLE_INTERVALS[name] for name in ("usage", "sessions", "merges")) >= 600


def test_a_build_that_differs_only_in_when_it_was_made_is_not_written_or_decoded(
    fake: FakeRtdb, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = [json_reply({"generated_at": at, "sessions": []}) for at in (1.5, 2.5)]
    decoded: list[Reply] = []
    data_of = publisher_mod.bridge.data_of
    monkeypatch.setattr(
        publisher_mod.bridge, "data_of", lambda reply, limit: decoded.append(reply) or data_of(reply, limit)
    )

    async def go() -> list[bool]:
        db = fake.rtdb()
        pub = Publisher(db, {"sessions": lambda: built[0]})
        out = [await pub.publish("sessions")]
        built.pop(0)
        out.append(await pub.publish("sessions"))
        await db.aclose()
        return out

    assert run(go()) == [True, False]
    assert len(decoded) == 1


def test_a_list_over_the_limit_of_an_answer_is_still_published(fake: FakeRtdb) -> None:
    """1d81e680-0: 3,588 sessions were 4.4 MB, so the phone kept a list from before the sessions he tapped."""
    rows = [{"id": n, "text": "x" * 1000} for n in range(5000)]

    async def go() -> bool:
        db = fake.rtdb()
        pub = Publisher(db, {"sessions": lambda: json_reply({"sessions": rows})})
        out = await pub.publish("sessions")
        await db.aclose()
        return out

    assert run(go())
    assert len(phone(fake, "sessions")["sessions"]) == 5000


def test_a_node_that_cannot_be_read_for_a_minute_is_on_the_banner_until_it_can(fake: FakeRtdb) -> None:
    clock = [0.0]
    broken = [True]

    def source() -> Reply:
        if broken[0]:
            raise OSError("disk")
        return json_reply({"sessions": []})

    async def go() -> list[str | None]:
        db = fake.rtdb()
        pub = Publisher(db, {"sessions": source}, clock=lambda: clock[0])
        seen = []
        for at in (0.0, 59.0, 60.0):
            clock[0] = at
            await pub.publish("sessions")
            seen.append(STUCK.cause)
        broken[0] = False
        await pub.publish("sessions")
        seen.append(STUCK.cause)
        await db.aclose()
        return seen

    assert run(go()) == [None, None, "sessions: disk", None]
