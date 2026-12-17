"""Requests older than 24 h leave requests/ (sweep.py): what goes, what stays, and in batches."""

import asyncio
from typing import Any

import pytest
from relayfakes import ROOT, req
from rtdb_relay.tests._fake_rtdb import FakeRtdb
from todoimpl.relay import sweep

NOW = 1_800_000_000.0
B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def rid_at(seconds: float, n: int = 0) -> str:
    """A ULID made at `seconds` (unix), `n` telling apart rids of one moment."""
    ms, head = int(seconds * 1000), ""
    for _ in range(10):
        ms, digit = divmod(ms, 32)
        head = B32[digit] + head
    return head + f"{n:016d}"


def test_ulid_ms_reads_the_time_in_the_name() -> None:
    assert sweep.ulid_ms(rid_at(NOW)) == int(NOW * 1000)


def test_old_requests_go_and_new_ones_stay(fake: FakeRtdb) -> None:
    old = rid_at(NOW - sweep.KEEP_S - 60)
    new = rid_at(NOW - sweep.KEEP_S + 60)
    for rid in (old, new):
        fake.set(f"{ROOT}/requests/{rid}/req", req("snapshot_refresh", {}))
        fake.set(f"{ROOT}/requests/{rid}/claim", {"lease": 1})
    fake.raw_set(f"{ROOT}/requests/not-a-ulid/req", {"kind": "x"})

    gone = asyncio.run(sweep.sweep(fake.rtdb(), NOW))

    assert gone == 1
    assert fake.get(f"{ROOT}/requests/{old}") is None
    assert fake.get(f"{ROOT}/requests/{new}/req") is not None
    assert fake.raw_get(f"{ROOT}/requests/not-a-ulid") is not None  # never a path built from a bad rid


def test_many_old_requests_go_in_batches(fake: FakeRtdb, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sweep, "BATCH", 3)
    rids = [rid_at(NOW - 2 * sweep.KEEP_S, n) for n in range(7)]
    for rid in rids:
        fake.set(f"{ROOT}/requests/{rid}/claim", {"lease": 1})
    patches: list[Any] = []
    rtdb = fake.rtdb()
    real = rtdb.patch

    async def counted(path: str, value: dict[str, Any]) -> None:
        patches.append(sorted(value))
        await real(path, value)

    monkeypatch.setattr(rtdb, "patch", counted)

    assert asyncio.run(sweep.sweep(rtdb, NOW)) == 7
    assert [len(p) for p in patches] == [3, 3, 1]
    assert fake.raw_get(f"{ROOT}/requests") is None


def test_an_empty_requests_node_is_fine(fake: FakeRtdb) -> None:
    assert asyncio.run(sweep.sweep(fake.rtdb(), NOW)) == 0


def test_the_sweeper_sweeps_after_each_hour(fake: FakeRtdb) -> None:
    rid = rid_at(NOW - 2 * sweep.KEEP_S)
    fake.set(f"{ROOT}/requests/{rid}/claim", {"lease": 1})
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        if len(slept) > 1:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(sweep.Sweeper(fake.rtdb(), now=lambda: NOW, sleep=sleep).run())

    assert slept == [sweep.EVERY_S, sweep.EVERY_S]
    assert fake.raw_get(f"{ROOT}/requests") is None
