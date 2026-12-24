"""The log of a node: a phone that holds any version gets to the newest one, by its changes or the whole value."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from relayfakes import ROOT
from rtdb_relay.rtdb import RtdbError
from rtdb_relay.seal import pruned
from rtdb_relay.tests._fake_rtdb import FakeRtdb
from todoimpl.http.reply import json_reply
from todoimpl.relay import difflog
from todoimpl.relay.publisher import Publisher
from todoimpl.relay.snaplog import KEY, SnapLog

CASES = json.loads((Path(__file__).parents[2] / "contracts" / "relay-diffs.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_the_operations_both_sides_know(case: dict[str, Any]) -> None:
    assert difflog.diff(case["old"], case["new"]) == case["op"]
    assert difflog.dumps(difflog.apply(case["op"], case["old"])) == difflog.dumps(case["new"])


def test_a_packed_value_comes_back_with_its_nulls() -> None:
    for value in ({"a": None, "b": {}}, {"text": "ż" * 500}):
        assert difflog.unpack(difflog.pack(value)) == value


def test_equal_values_need_no_operation() -> None:
    assert difflog.diff({"a": [1]}, {"a": [1]}) is None


def forward(log: dict[str, Any], held: tuple[dict[str, Any], Any]) -> tuple[dict[str, Any], Any] | None:
    """Apply what came after the held entry, as the app does; None: the whole value is needed."""
    head, value = held
    keys = sorted(k for k in log["d"] if k >= KEY.format(head["rev"]))
    if not keys or log["d"][keys[0]]["n"] != head["n"]:
        return None
    for key in keys[1:]:
        entry = log["d"][key]
        if "f" in entry or entry["rev"] != head["rev"] + 1:
            return None
        head, value = entry, difflog.apply(difflog.unpack(entry), value)
    return head, value


def read(log: dict[str, Any], held: tuple[dict[str, Any], Any] | None) -> tuple[dict[str, Any], Any]:
    new = held and forward(log, held)
    if not new:
        new = forward(log, (log["full"], difflog.unpack(log["full"])))
    assert new is not None
    return new


def test_every_version_leads_to_the_newest_and_old_entries_leave(fake: FakeRtdb) -> None:
    board: dict[str, Any] = {
        "n": 0,
        "none": None,
        "tasks": [{"id": str(i), "t": f"{i * 7919}"} for i in range(60)],
    }

    async def go() -> None:
        db = fake.rtdb()
        pub = Publisher(db, {"board": lambda: json_reply(board)})
        await pub.start()
        phones: list[Any] = [None]
        by_change = most = 0
        for n in range(1, 120):
            board["n"] = n
            board["tasks"][n % 60]["t"] = f"changed {n}"
            assert await pub.publish("board")
            log = fake.get(f"{ROOT}/log/board")
            most = max(most, len(log["d"]))
            want = difflog.dumps(pruned(board))
            assert difflog.dumps(read(log, None)[1]) == want
            for i, held in enumerate(phones):
                by_change += bool(held and forward(log, held))
                if i == n % len(phones):  # each phone reads at its own times
                    phones[i] = read(log, held)
                    assert difflog.dumps(phones[i][1]) == want
            if n % 10 == 0:
                phones.append(None)
        await db.aclose()
        assert by_change > 100
        assert most < 60

    asyncio.run(go())


def test_a_restart_or_a_failed_write_begins_the_log_anew(fake: FakeRtdb) -> None:
    board: dict[str, Any] = {"text": " ".join(str(i * 7919) for i in range(200)), "n": 0}

    async def publish(pub: Publisher) -> dict[str, Any]:
        board["n"] += 1
        await pub.publish("board")
        return fake.get(f"{ROOT}/log/board")

    async def go() -> None:
        db = fake.rtdb()
        pub = Publisher(db, {"board": lambda: json_reply(board)})
        await pub.start()
        await publish(pub)
        log = await publish(pub)
        held = read(log, None)
        assert len(log["d"]) == 2

        fake.fail["PATCH", "/log/board"] = 500
        with pytest.raises(RtdbError):
            await publish(pub)
        fake.fail.clear()
        log = await publish(pub)
        assert log["d"] == {KEY.format(pub.rev["board"]): log["d"][KEY.format(pub.rev["board"])]}, sorted(
            log["d"]
        )
        assert forward(log, held) is None
        assert read(log, held)[1] == board

        await publish(pub)
        again = Publisher(db, {"board": lambda: json_reply(board)})
        await again.start()
        log = await publish(again)
        assert list(log["d"]) == [KEY.format(again.rev["board"])]
        assert read(log, held)[1] == board
        await db.aclose()

    asyncio.run(go())


def test_old_numbers_of_another_log_are_not_taken_for_its_own() -> None:
    first, second = SnapLog(), SnapLog()
    held = first.write(1, {"a": 1})["full"]
    assert (
        forward({"d": {KEY.format(1): second.write(1, {"a": 2})[f"d/{KEY.format(1)}"]}}, (held, {"a": 1}))
        is None
    )


def test_a_value_equal_but_for_its_order_or_type_is_written_whole() -> None:
    log = SnapLog()
    log.write(1, {"a": 1, "b": {"c": "x" * 90}})
    body = log.write(2, {"a": True, "b": {"c": "x" * 90}})
    assert difflog.unpack(body["full"])["a"] is True
    whole = log.write(3, {"b": {"c": "x" * 90}, "a": True})
    assert list(difflog.unpack(whole["full"])) == ["b", "a"]


def test_entries_a_failed_write_should_have_removed_leave_with_the_next() -> None:
    log = SnapLog([KEY.format(1), KEY.format(2)])
    assert log.write(3, {"a": 1})[f"d/{KEY.format(1)}"] is None
    log.restart()
    log.write(4, {"a": 2})
    log.restart()
    body = log.write(5, {"a": 3})
    assert [body[f"d/{KEY.format(n)}"] for n in (1, 2, 3, 4)] == [None] * 4


def test_the_same_value_again_is_an_empty_step() -> None:
    log = SnapLog()
    log.write(1, {"text": "y" * 400})
    entry = log.write(2, {"text": "y" * 400})[f"d/{KEY.format(2)}"]
    assert difflog.unpack(entry) == {"o": {}}
