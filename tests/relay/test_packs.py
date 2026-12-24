"""A phone that reads the pack and the deltas ends with the node the Router answered, whatever happened."""

import asyncio
import json
import random
from collections.abc import Awaitable, Callable
from typing import Any

from contract_lib import validate
from relayfakes import ROOT, answer, phone, req
from rtdb_relay.tests._fake_rtdb import FakeRtdb
from todoimpl.http.reply import json_reply
from todoimpl.relay import packs
from todoimpl.relay.packs import SHARE, key, unpacked
from todoimpl.relay.publisher import Publisher

RNG = random.Random(3)  # noqa: S311 - test data


def rows(count: int = 60) -> list[dict[str, Any]]:
    return [{"id": f"s{i}", "text": f"{RNG.random()}", "n": 0, "none": None} for i in range(count)]


def play(fake: FakeRtdb, body: dict[str, Any], steps: Callable[[Publisher], Awaitable[None]]) -> None:
    async def go() -> None:
        db = fake.rtdb()
        pub = Publisher(db, {"sessions": lambda: json_reply(body)})
        await pub.start()
        await steps(pub)
        await db.aclose()

    asyncio.run(go())


def test_a_change_of_one_row_is_a_small_delta_and_no_new_pack(fake: FakeRtdb) -> None:
    body = {"sessions": rows()}

    async def steps(pub: Publisher) -> None:
        assert await pub.publish("sessions")
        body["sessions"][7]["n"] = 1
        assert await pub.publish("sessions")

    play(fake, body, steps)
    assert fake.get(f"{ROOT}/pack/sessions")["rev"] == 1
    assert len(fake.get(f"{ROOT}/delta/sessions/{key(2)}")["z"]) < 100
    assert phone(fake) == body
    raw = fake.raw_get(f"{ROOT}")
    assert set(raw["pack"]["sessions"]) == set(raw["delta"]["sessions"][key(2)]) == {"_e2e"}


def test_every_rev_reads_back_over_packs_dropped_deltas_and_restarts(fake: FakeRtdb) -> None:
    body: dict[str, Any] = {"sessions": rows()}
    seen: dict[int, tuple[int, str, Any]] = {}
    packs = set()

    async def steps(pub: Publisher) -> None:
        for _ in range(40):
            for row in RNG.sample(body["sessions"], 5):
                row["text"] = f"{RNG.random()}"
            body["sessions"].insert(0, body["sessions"].pop(RNG.randrange(len(body["sessions"]))))
            body["sessions"][-1:] = rows(1)
            await pub.publish("sessions")
            state = pub._packs["sessions"]
            seen[pub.rev["sessions"]] = (pub.rev["sessions"], state.id, json.loads(json.dumps(body)))
            packs.add(state.at)
            assert phone(fake) == body
            total = sum(state.sizes.values())
            after = sum(n for rev, n in state.sizes.items() if rev > state.at)
            assert after <= max(state.size, 4096) * SHARE
            assert total <= max(state.size, 4096) * 1.5
            assert sorted(fake.get(f"{ROOT}/delta/sessions") or {}) == [key(r) for r in sorted(state.sizes)]

    for _ in range(3):  # a restart each time
        play(fake, body, steps)
    assert max(seen) == 120  # the same node after a restart is no rev of its own
    assert 3 < len(packs) < 60
    for start in seen.values():
        assert phone(fake, start=start) == body


def test_the_same_node_after_a_restart_is_not_written(fake: FakeRtdb) -> None:
    body = {"sessions": rows(3)}
    wrote = []

    async def steps(pub: Publisher) -> None:
        wrote.append(await pub.publish("sessions"))

    play(fake, body, steps)
    play(fake, body, steps)
    assert wrote == [True, False]
    assert fake.get(f"{ROOT}/rev/sessions") == 1


def test_a_tree_that_does_not_add_up_is_packed_anew(fake: FakeRtdb) -> None:
    body = {"sessions": rows()}

    async def steps(pub: Publisher) -> None:
        body["sessions"][0]["n"] += 1
        await pub.publish("sessions")

    play(fake, body, steps)
    play(fake, body, steps)
    delta = f"{ROOT}/delta/sessions/{key(2)}"
    for broken in ({**fake.get(delta), "was": "another"}, {**fake.get(delta), "z": "AAAA"}, None):
        before = fake.get(f"{ROOT}/rev/sessions")
        fake.set(f"{ROOT}/delta/sessions/{key(before)}", broken)
        fake.set(f"{ROOT}/pack/sessions", {**fake.get(f"{ROOT}/pack/sessions"), "rev": before - 1})
        play(fake, body, steps)
        assert fake.get(f"{ROOT}/pack/sessions")["rev"] == before + 1
        assert not fake.get(f"{ROOT}/delta/sessions")
        assert phone(fake) == body


def test_a_first_board_after_a_restart_reaches_the_pinger_unchanged(fake: FakeRtdb) -> None:
    seen: list[tuple[Any, Any]] = []

    async def on_board(old: Any, new: Any) -> None:
        seen.append((old, new))

    async def go() -> None:
        db = fake.rtdb()
        pub = Publisher(db, {"board": lambda: json_reply({"tasks": [1]})}, on_board=on_board)
        await pub.start()
        await pub.publish("board")
        await db.aclose()

    asyncio.run(go())
    asyncio.run(go())
    assert seen == [(None, {"tasks": [1]})] * 2


def says(data: dict[str, Any]) -> Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]:
    async def handler(_body: dict[str, Any]) -> dict[str, Any]:
        return {"data": data}

    return handler


def test_a_read_is_answered_packed_only_when_the_app_asks_and_it_is_shorter(fake: FakeRtdb) -> None:
    card = {"id": "abcd1234-0", "log": "the same line\n" * 500, "none": None}
    handlers = {"task_detail": says(card), "snapshot_refresh": says({"a": 1})}
    asked = req("task_detail", {"card": "abcd1234-0"}, z=1)
    big, small, old = answer(
        fake,
        lambda _db: handlers,
        [asked, req("snapshot_refresh", {}, z=1), req("task_detail", asked["body"])],
    )
    assert "data" not in big
    assert unpacked(big["z"]) == card  # `none` too: RTDB drops a null from `data`, not from `z`
    assert len(json.dumps(big)) * 10 < len(json.dumps(old))
    assert small["data"] == {"a": 1}
    assert "z" not in small
    assert old["data"]["log"] == card["log"]
    assert "z" not in old
    for result in (big, small, old):
        validate("relay-result", result)


def test_a_click_and_a_refusal_are_never_packed(fake: FakeRtdb) -> None:
    said = "the same word " * 500
    body = {"card": "abcd1234-0", "args": {}}
    clicked, refused = answer(
        fake, lambda _db: {"task_go": says({"said": said})}, [req("task_go", body, z=1), req("nope", {}, z=1)]
    )
    assert clicked["data"] == {"said": said}
    assert refused["ok"] is False
    assert packs.answer(refused) == refused
