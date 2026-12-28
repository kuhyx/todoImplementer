"""Boards, clients and a fake sender for the pinger tests."""

import asyncio
from typing import Any

from relayfakes import ROOT
from rtdb_relay.tests._fake_rtdb import FakeRtdb
from todoimpl.relay.pinger import Pinger
from todoimpl.relay.server import CURRENT

OLD_APP = {"platform": "android", "app": "1.0.0", "build": 1, "seen": 1, "fcm": "a-token-from-before-notify"}


def card(cid: str, column: str = "backlog", status: str = "backlog", needs: Any = None) -> dict[str, Any]:
    return {"id": cid, "column": column, "status": status, "needs": needs}


def needs(kind: str = "claude_question", category: str = "questions") -> dict[str, Any]:
    return {"kind": kind, "text": "t", "category": category, "effort": 1}


def board(*cards: dict[str, Any], sessions: tuple[dict[str, Any], ...] = ()) -> dict[str, Any]:
    """The shape of /api/board: columns hold counts, the cards are in `tasks`, his own sessions in `sessions`."""
    columns = ("backlog", "running", "needs_you", "done")
    counts = [{"id": c, "label": c, "count": sum(x["column"] == c for x in cards)} for c in columns]
    return {"columns": counts, "tasks": list(cards), "sessions": list(sessions)}


def session(kind: str, column: str, sid: str = "s") -> dict[str, Any]:
    return {"id": sid, "column": column, "kind": kind}


ASKING = card("a", "needs_you", "needs_you", needs())
AUTO = card("b", "needs_you", "needs_you", needs(category="auto"))
SHIPPING = card("c", "running", "shipping")  # a green card ships itself (T2060): it never pings
FINISHED = card("e", "needs_you", "finished")
FAILED = card("d", "needs_you", "needs_you", needs("run_failed", "action"))


class FakeSender:
    """Records what it sends; `error` makes send() fail."""

    def __init__(self, error: Exception | None = None) -> None:
        self.sent: list[dict[str, str]] = []
        self.quiet: list[bool] = []
        self.error = error

    async def send(self, data: dict[str, str], *, quiet: bool = False) -> None:
        if self.error is not None:
            raise self.error
        self.quiet.append(quiet)
        self.sent.append(data)


def client(*, notify: bool) -> dict[str, Any]:
    return {"platform": "android", "app": "1.0.0", "build": 1, "seen": 1, "notify": notify}


def with_clients(fake: FakeRtdb) -> None:
    """Two devices that want pings (p1, w1), one with notifications off (p2), one with an old app (p0)."""
    fake.set(f"{ROOT}/presence/clients/p0", OLD_APP)
    fake.set(f"{ROOT}/presence/clients/p1", client(notify=True))
    fake.set(f"{ROOT}/presence/clients/p2", client(notify=False))
    fake.set(f"{ROOT}/presence/clients/w1", client(notify=True))


def notify_test(fake: FakeRtdb, out: FakeSender, dev: str, last: Any = None) -> dict[str, Any]:
    """Answer one notify_test as device `dev`, the last published board being `last`."""

    async def go() -> dict[str, Any]:
        db = fake.rtdb()
        pings = Pinger(db, out, now=lambda: 1.0)
        if last is not None:
            await pings.on_board(None, last)
        token = CURRENT.set({"dev": dev})
        try:
            return await pings.notify_test({})
        finally:
            CURRENT.reset(token)
            await db.aclose()

    return asyncio.run(go())
