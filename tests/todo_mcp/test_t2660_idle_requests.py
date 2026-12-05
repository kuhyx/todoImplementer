"""10c92a78-5: the board's periodic read costs one request per listing, not one per note."""

from __future__ import annotations

import time

from fake_todo_mcp import FakeTodoMcp
from todoimpl.service.cache import TaskCache
from todoimpl.todo_mcp.client import BODY_TTL, TodoClient


def _gets(fake: FakeTodoMcp) -> int:
    return sum(1 for name, _ in fake.calls if name == "get_task")


def _seed(fake: FakeTodoMcp, count: int = 5) -> None:
    for number in range(count):
        fake.seed(f"kuhyx/r{number}", f"r{number} todos", f"body {number}")


class _Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_t2660_a_second_listing_inside_the_age_reads_no_body(fake: FakeTodoMcp) -> None:
    _seed(fake)
    clock = _Clock()
    client = TodoClient(fake.url, fake.token, clock=clock)
    first = client.list_tasks(full=True, max_age=BODY_TTL)
    assert _gets(fake) == 5
    clock.now += 10
    assert client.list_tasks(full=True, max_age=BODY_TTL) == first
    assert _gets(fake) == 5  # one list_tasks request, no get_task


def test_t2660_a_body_is_read_again_after_the_age_and_without_one(fake: FakeTodoMcp) -> None:
    _seed(fake, 2)
    clock = _Clock()
    client = TodoClient(fake.url, fake.token, clock=clock)
    client.list_tasks(full=True, max_age=BODY_TTL)
    client.list_tasks(full=True)  # no max_age: every body read again
    assert _gets(fake) == 4
    clock.now += BODY_TTL + 1
    client.list_tasks(full=True, max_age=BODY_TTL)
    assert _gets(fake) == 6


def test_t2660_a_changed_list_line_or_own_write_reads_the_body_again(fake: FakeTodoMcp) -> None:
    _seed(fake, 2)
    clock = _Clock()
    client = TodoClient(fake.url, fake.token, clock=clock)
    other = TodoClient(fake.url, fake.token, clock=clock)
    notes = client.list_tasks(full=True, max_age=BODY_TTL)
    other.update_task(notes[0].id, priority="high")  # another client of this process writes
    seen = client.list_tasks(full=True, max_age=BODY_TTL)
    assert seen[0].priority == "high"
    before = _gets(fake)
    client.update_task(notes[1].id, body="new body")
    after = client.list_tasks(full=True, max_age=BODY_TTL)
    assert after[1].body == "new body"
    assert _gets(fake) >= before + 2  # update_task's own read plus the listing's re-read


def test_t2660_an_idle_board_backs_off_and_a_poke_reads_fast_again() -> None:
    reads: list[int] = []
    cache = TaskCache(lambda: reads.append(1) or [], interval=0.02)
    cache.start()
    try:
        time.sleep(0.6)
        idle = len(reads)
        assert idle < 20  # a flat 0.02 s would read ~30 times
        cache.poke()
        time.sleep(0.1)
        assert len(reads) > idle  # the poke read at once, not after the backed-off wait
    finally:
        cache.stop()
