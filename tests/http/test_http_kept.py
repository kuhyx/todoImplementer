"""A polled GET never waits on a slow build (todoimpl/http/kept.py)."""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING

from todoimpl.http.kept import Kept
from todoimpl.http.pack import tag_of
from todoimpl.http.reply import json_reply

if TYPE_CHECKING:
    from pathlib import Path


def test_a_slow_build_hands_out_the_last_answer() -> None:
    gate, calls = threading.Event(), []
    gate.set()

    def build():  # noqa: ANN202
        calls.append(1)
        gate.wait(10)
        return json_reply(len(calls))

    kept = Kept(build)
    assert kept.get().body == b"1"
    gate.clear()
    began = time.monotonic()
    assert [kept.get().body, kept.get().body] == [b"1", b"1"]
    assert time.monotonic() - began < 1
    assert len(calls) == 2  # the second caller joined the running build
    gate.set()


def test_after_a_write_only_a_newer_build_counts() -> None:
    state = {"value": "old"}
    kept = Kept(lambda: json_reply(state["value"]))
    assert kept.get().body == b'"old"'
    state["value"] = "new"
    kept.wrote()
    assert kept.get().body == b'"new"'


def test_a_restart_answers_with_the_stored_body(tmp_path: Path) -> None:
    store, gate = tmp_path / "board.json", threading.Event()
    Kept(lambda: json_reply("kept"), store).get()
    for _ in range(100):
        if store.exists():
            break
        time.sleep(0.01)

    def slow():  # noqa: ANN202
        gate.wait(10)
        return json_reply("fresh")

    assert Kept(slow, store).get().body == b'"kept"'
    gate.set()


def test_a_stored_board_carries_this_servers_build_and_the_relay_waits_for_a_new_one(tmp_path: Path) -> None:
    store = tmp_path / "board.json"
    store.write_text('{"build":"old","columns":[]}')
    kept = Kept(lambda: json_reply({"build": "new", "columns": [1]}), store, version="new")
    assert kept._reply is not None
    assert kept._reply.body == b'{"build":"new","columns":[]}'
    assert kept.built().body == b'{"build":"new","columns":[1]}'  # a ping never compares with the stored one


def test_a_torn_store_reads_as_none(tmp_path: Path) -> None:
    store = tmp_path / "board.json"
    store.write_text('{"build":')
    assert Kept(lambda: json_reply(1), store).get().body == b"1"


def test_readers_share_a_young_build_until_a_click() -> None:
    calls: list[int] = []

    def build():  # noqa: ANN202
        calls.append(1)
        return json_reply(len(calls))

    kept = Kept(build, share=60)
    assert [kept.get().body, kept.get().body, kept.built().body] == [b"1"] * 3
    kept.wrote()
    assert kept.get().body == b"2"


def test_a_held_read_waits_for_news_and_a_click_wakes_it() -> None:
    state = {"value": "old"}
    kept = Kept(lambda: json_reply(state["value"]), share=60)
    tag = tag_of(kept.get()) or ""
    began = time.monotonic()
    assert tag_of(kept.held(tag, 0.2)) == tag  # nothing new: the same answer once the wait is over
    assert time.monotonic() - began >= 0.2

    def click() -> None:
        state["value"] = "new"
        kept.wrote()

    threading.Timer(0.1, click).start()
    began = time.monotonic()
    assert kept.held(tag, 20).body == b'"new"'
    assert time.monotonic() - began < 2
