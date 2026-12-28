"""notify_test (one ping to the asking device), odd presence nodes, and which cause the board banner shows."""

import asyncio
from pathlib import Path

import pytest
from pingfakes import ASKING, FakeSender, board, notify_test, with_clients
from relayfakes import ROOT
from rtdb_relay.rtdb import RtdbError
from rtdb_relay.server import RequestError
from rtdb_relay.tests._fake_rtdb import FakeRtdb
from todoimpl.credits import marks
from todoimpl.relay.pinger import Pinger
from todoimpl.relay.status import NOTIFY, STATUS


def test_notify_test_pings_with_the_counts_of_now(fake: FakeRtdb) -> None:
    with_clients(fake)
    out = FakeSender()
    assert notify_test(fake, out, "p1", board(ASKING)) == {}
    assert out.sent == [{"v": "1", "needs_you": "1", "finished": "0", "failed": "0", "at": "0000000001000"}]


@pytest.mark.parametrize(
    "dev",
    [
        "p0",  # an app from before `notify`
        "p2",  # notifications off on that device
        "nobody",
        "../snap",  # never a path outside presence/clients
    ],
)
def test_notify_test_refusals(fake: FakeRtdb, dev: str) -> None:
    with_clients(fake)
    out = FakeSender()
    with pytest.raises(RequestError) as caught:
        notify_test(fake, out, dev)
    assert (caught.value.code, out.sent) == ("not_found", [])


def test_notify_test_send_failure_may_be_retried(fake: FakeRtdb) -> None:
    with_clients(fake)
    with pytest.raises(RequestError) as caught:
        notify_test(fake, FakeSender(RtdbError("PUT x: HTTP 503")), "p1")
    assert (caught.value.code, caught.value.retry) == ("upstream_unavailable", True)
    assert NOTIFY.cause == "PUT x: HTTP 503"


def test_no_presence_node_pings_nobody(fake: FakeRtdb) -> None:
    fake.set(f"{ROOT}/presence/clients", None)
    out = FakeSender()

    async def go() -> None:
        db = fake.rtdb()
        pings = Pinger(db, out)
        await pings.idle()  # nothing scheduled: returns at once
        await pings.broadcast()
        await db.aclose()

    asyncio.run(go())
    assert out.sent == []


def test_relay_cause_wins_over_the_notification_cause(tmp_path: Path) -> None:
    NOTIFY.fail("no key")
    STATUS.fail("no session")
    assert marks.active_alert(tmp_path, 0.0)["text"] == "Phone relay is off: no session"  # type: ignore[index]
    STATUS.ok()
    assert marks.active_alert(tmp_path, 0.0)["text"] == "Phone notifications are off: no key"  # type: ignore[index]
