"""The pinger: which board changes ping, coalescing, every client with a token, failures on the banner."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from pingfakes import (
    ASKING,
    AUTO,
    FAILED,
    FINISHED,
    PHONE,
    SHIPPING,
    WEB,
    FakeSender,
    board,
    card,
    needs,
    session,
    with_clients,
)
from rtdb_relay.tests._fake_rtdb import FakeRtdb
from todoimpl.relay import pinger
from todoimpl.relay.fcm import BadKeyError, FcmError, UnregisteredError
from todoimpl.relay.pinger import Pinger
from todoimpl.relay.status import NOTIFY

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pinger, "COALESCE_S", 0.0)
    monkeypatch.setattr(pinger, "SETTLE_S", 0.0)


class OneClient:
    """A database with one phone."""

    async def get(self, path: str) -> object:
        return {"p1": {"fcm": PHONE}}


def told(monkeypatch: pytest.MonkeyPatch, *steps: tuple[float, Any]) -> list[tuple[bool, str, str]]:
    """Show the pinger each (second, board); return (quiet, needs_you, finished) of each ping, ticking 2 s."""
    monkeypatch.setattr(pinger, "SETTLE_S", 20.0)
    out, clock, real_sleep = FakeSender(), [0.0], asyncio.sleep

    async def go() -> None:
        pings, last = Pinger(OneClient(), out, now=lambda: clock[0]), None  # type: ignore[arg-type]
        todo = list(steps)
        for second in range(0, 200, 2):
            clock[0] = float(second)
            while todo and todo[0][0] <= second:
                await pings.on_board(last, todo[0][1])
                last = todo.pop(0)[1]
            for _ in range(12):
                await real_sleep(0)
        await pings.idle()

    asyncio.run(go())
    return [(q, d["needs_you"], d["finished"]) for q, (_, d) in zip(out.quiet, out.sent, strict=True)]


RESTS = card("e", "running", "working")


def test_a_card_that_waits_a_moment_only_is_no_news(monkeypatch: pytest.MonkeyPatch) -> None:
    """5810f172-0: "shows notification that something is finished ... when i open it that is not the case"."""
    assert told(monkeypatch, (0, board(RESTS)), (10, board(FINISHED)), (24, board(RESTS))) == []
    assert told(monkeypatch, (0, board(RESTS)), (10, board(FINISHED))) == [(False, "0", "1")]


def test_a_card_that_stops_waiting_is_taken_back_quietly(monkeypatch: pytest.MonkeyPatch) -> None:
    both, one = board(FINISHED, ASKING), board(FINISHED, card("a", "running", "working"))
    steps = ((0, board(RESTS)), (10, both), (60, one), (90, board(RESTS)))
    assert told(monkeypatch, *steps) == [(False, "1", "1"), (True, "0", "1"), (True, "0", "0")]


def test_the_count_leaves_out_a_card_that_has_not_settled(monkeypatch: pytest.MonkeyPatch) -> None:
    steps = ((0, board(RESTS)), (10, board(FINISHED)), (24, board(FINISHED, ASKING)))
    assert told(monkeypatch, *steps) == [(False, "0", "1"), (False, "1", "1")]


@pytest.mark.parametrize(
    ("old", "new", "fires"),
    [
        (None, board(ASKING), False),  # the first publish after a start is not a change
        (board(card("a")), board(ASKING), True),
        (board(), board(ASKING), True),  # a new card straight into Needs you
        (board(ASKING), board(ASKING), False),  # still there: no second ping
        (board(card("b")), board(AUTO), False),  # the server heals auto itself
        (board(card("c", "running", "working")), board(SHIPPING), False),  # T2060: no ready ping
        (board(card("e", "running", "working")), board(FINISHED), True),  # says done: he waits on it
        (board(ASKING), board(card("a", "needs_you", "finished")), True),  # it asked, now it says done
        (board(), board(sessions=(session("needs", "needs_you"),)), True),  # his own sessions too
        (
            board(sessions=(session("working", "running"),)),
            board(sessions=(session("finished", "needs_you"),)),
            True,
        ),
        (board(sessions=(session("finished", "needs_you"),)), board(sessions=(session("done", "done"),)), False),
        (
            board(ASKING),
            board(card("a", "needs_you", "needs_you", needs("run_failed", "action")), FAILED),
            True,
        ),
        (board(SHIPPING), board(card("c", "done", "done")), False),
        ({"tasks": "odd"}, {"tasks": [{"id": "x"}, 3, {"id": 5}], "sessions": None}, False),
    ],
)
def test_which_changes_are_news(old: Any, new: Any, fires: bool) -> None:
    out = FakeSender()

    async def go() -> None:
        pings = Pinger(OneClient(), out, now=lambda: 1.0)  # type: ignore[arg-type]
        await pings.on_board(old, new)
        await pings.idle()

    asyncio.run(go())
    assert (False in out.quiet) is fires


def test_ping_holds_counts_only() -> None:
    assert pinger.ping(pinger.marked(board(ASKING, AUTO, SHIPPING, FAILED, FINISHED)), 1_800_000_000_123) == {
        "v": "1",
        "needs_you": "2",
        "finished": "1",
        "failed": "1",
        "at": "1800000000123",
    }


def pinged(fake: FakeRtdb, out: FakeSender, *changes: tuple[Any, Any], now: float = 1.0) -> None:
    """Publish each (old, new) board change, then wait for the ping to go out."""

    async def go() -> None:
        db = fake.rtdb()
        pings = Pinger(db, out, now=lambda: now)
        for old, new in changes:
            await pings.on_board(old, new)
        await pings.idle()
        await db.aclose()

    asyncio.run(go())


def test_changes_coalesce_into_one_ping_to_every_token(fake: FakeRtdb) -> None:
    with_clients(fake)
    out = FakeSender()
    pinged(
        fake,
        out,
        (board(card("a")), board(ASKING)),
        (board(ASKING), board(ASKING, SHIPPING)),
        (board(ASKING, SHIPPING), board(ASKING, SHIPPING)),
        now=1_800_000_000.5,
    )
    assert sorted(t for t, _ in out.sent) == [PHONE, WEB]
    assert {d["needs_you"] for _, d in out.sent} == {"1"}
    assert out.sent[0][1]["at"] == "1800000000500"


def test_no_clients_sends_nothing(fake: FakeRtdb) -> None:
    out = FakeSender()
    pinged(fake, out, (board(), board(ASKING)))
    assert out.sent == []
    assert NOTIFY.cause is None


def test_a_failing_send_goes_on_the_banner_and_a_good_one_clears_it(fake: FakeRtdb) -> None:
    with_clients(fake)
    out = FakeSender(FcmError("FCM said 503"))
    pinged(fake, out, (board(), board(ASKING)))
    assert NOTIFY.cause == "FCM said 503"
    out.error = None
    pinged(fake, out, (board(), board(FAILED)))
    assert NOTIFY.cause is None
    assert NOTIFY.alert(0) is None


def test_an_unregistered_token_is_skipped_quietly(fake: FakeRtdb) -> None:
    with_clients(fake)
    pinged(fake, FakeSender(UnregisteredError("FCM said 404")), (board(), board(ASKING)))
    assert NOTIFY.cause is None


def test_check_puts_a_missing_key_on_the_banner() -> None:
    out = FakeSender(BadKeyError("no Firebase service-account key at x"))
    Pinger(None, out).check()  # type: ignore[arg-type]
    assert NOTIFY.alert(100) == {
        "kind": "relay",
        "text": "Phone notifications are off: no Firebase service-account key at x",
        "until": 3700,
    }
    out.error = None
    Pinger(None, out).check()  # type: ignore[arg-type]
    assert NOTIFY.cause is None


def test_a_broken_read_in_the_background_goes_on_the_banner() -> None:
    class Broken:
        async def get(self, path: str) -> object:
            raise RuntimeError

    async def go() -> None:
        pings = Pinger(Broken(), FakeSender())  # type: ignore[arg-type]
        await pings.on_board(board(), board(ASKING))
        await pings.idle()

    asyncio.run(go())
    assert NOTIFY.cause == "RuntimeError"


def test_the_real_board_reaches_the_pinger() -> None:
    """2026-12-25: the pinger read `columns[].items`, which /api/board does not have, and never pinged once."""
    schema = json.loads((CONTRACTS / "board.schema.json").read_text(encoding="utf-8"))
    assert {"tasks", "sessions"} <= set(schema["properties"])
    assert set(pinger.cards(board(ASKING, sessions=(session("needs", "needs_you"),)))) == {"tasks/a", "sessions/s"}
