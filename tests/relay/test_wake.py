"""The node that app-store streams: its shape, its place, and news that a correction must not hide."""

import asyncio
from typing import Any

import pytest
from contract_lib import validate
from pingfakes import ASKING, board
from rtdb_relay.rtdb import Rtdb, RtdbError
from rtdb_relay.tests._fake_rtdb import DB, FakeRtdb
from todoimpl.relay import pinger
from todoimpl.relay.connect import NsRtdb
from todoimpl.relay.layout import LAYOUT
from todoimpl.relay.wake import Sender

NODE = "wake/v1/com-kuhy-todo_implementer"


def ping(at: int) -> dict[str, str]:
    return pinger.ping(pinger.marked(board(ASKING)), at)


def sent(fake: FakeRtdb, *pings: tuple[int, bool], db: Rtdb | None = None) -> dict[str, Any]:
    """Send each (at, quiet) with one new Sender; return the node as it is stored, in clear."""

    async def go() -> None:
        on = db or fake.rtdb()
        out = Sender(on)
        for at, quiet in pings:
            await out.send(ping(at), quiet=quiet)
        await on.aclose()

    asyncio.run(go())
    node: dict[str, Any] = fake.raw_get(NODE)
    return node


def test_a_ping_is_one_clear_node_as_the_contract_says(fake: FakeRtdb) -> None:
    node = sent(fake, (1_800_000_000_500, False))
    validate("relay-nodes", node, "wake")
    assert node["id"].startswith("1800000000500-")
    assert node["at"] == 1_800_000_000_500
    assert node["data"] == {**ping(1_800_000_000_500), "quiet": "0", "news": "1800000000500"}


def test_each_write_is_a_new_event(fake: FakeRtdb) -> None:
    assert sent(fake, (5, False))["id"] != sent(fake, (5, False))["id"]


def test_a_correction_names_the_news_it_covers(fake: FakeRtdb) -> None:
    data = sent(fake, (5, False), (9, True))["data"]
    assert (data["quiet"], data["news"]) == ("1", f"{5:013d}")


def test_a_correction_after_a_restart_still_names_it(fake: FakeRtdb) -> None:
    sent(fake, (5, False))
    assert sent(fake, (9, True))["data"]["news"] == f"{5:013d}"


@pytest.mark.parametrize("before", [None, "odd", {"data": "odd"}, {"data": {"news": 5}}])
def test_a_correction_with_no_news_before_it(fake: FakeRtdb, before: Any) -> None:
    fake.raw_set(NODE, before)
    node = sent(fake, (9, True))
    validate("relay-nodes", node, "wake")
    assert node["data"]["news"] == ""


def test_news_that_was_not_written_comes_with_the_next_correction(fake: FakeRtdb) -> None:
    async def go() -> None:
        db = fake.rtdb()
        out = Sender(db)
        fake.fail["PUT", f"/{NODE}"] = 503
        with pytest.raises(RtdbError):
            await out.send(ping(5))
        fake.fail.clear()
        await out.send(ping(9), quiet=True)
        await db.aclose()

    asyncio.run(go())
    assert fake.raw_get(NODE)["data"]["news"] == f"{5:013d}"


def test_a_sandbox_relay_stays_in_its_sandbox(fake: FakeRtdb) -> None:
    async def token() -> str:
        return fake.token

    db = NsRtdb(DB, token, fake.client(), root=LAYOUT.root, space="sandbox/x")
    assert sent(fake, (5, False), db=db) is None
    assert fake.raw_get(f"sandbox/x/{NODE}")["at"] == 5
