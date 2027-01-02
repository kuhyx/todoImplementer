"""The server keeps the Dart watcher of the builds running, and watches itself without it."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

import pytest
from runnerfakes import executable
from todoimpl.runner import dartside, keeper, watchprogram

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


class Ceiling:
    """The Python half; it says when it starts and stops."""

    def __init__(self, log: list[str]) -> None:
        self.log = log

    def start(self) -> None:
        self.log.append("start")

    def stop(self) -> None:
        self.log.append("stop")


class Board:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.path, self.runs, self.python = tmp_path / "watch_builds", tmp_path / "runs", list[str]()
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.bus = self
        monkeypatch.setattr(dartside, "program", lambda *_names: self.path if self.path.exists() else None)
        self.sweeps = list[str]()
        self.watch = watchprogram.BuildWatch(
            self, tmp_path, lambda: Ceiling(self.python), retry=0.05, sweeper=lambda: Ceiling(self.sweeps)
        )

    def publish(self, card: str, event: dict[str, Any]) -> None:
        self.events.append((card, event))

    def build(self, body: str) -> None:
        new = self.path.with_suffix(".new")
        executable(new, f'#!/bin/bash\necho "$TODOIMPL_HOME" >> {self.runs}\n{body}\n')
        new.replace(self.path)

    def count(self) -> int:
        return len(self.runs.read_text().splitlines()) if self.runs.exists() else 0


@pytest.fixture
def board(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Board]:
    found = Board(tmp_path, monkeypatch)
    yield found
    found.watch.stop()


def _until(check: Any) -> None:
    deadline = time.monotonic() + 10
    while not check():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_it_tells_the_card_what_the_program_says_and_a_bad_line_ends_nothing(
    board: Board, tmp_path: Path
) -> None:
    board.build('echo no; echo \'{"card": "c1-0", "text": "reclaimed: cmake, 120 s"}\'; cat')
    board.watch.start()
    board.watch.start()
    _until(lambda: board.events)
    ((card, event),) = board.events
    assert (card, event["type"], event["kind"], event["text"]) == (
        "c1-0",
        "activity",
        "system",
        "reclaimed: cmake, 120 s",
    )
    assert board.runs.read_text() == f"{tmp_path}\n"
    board.watch.stop()
    assert (board.count(), board.python) == (1, [])


def test_without_the_program_python_watches_until_it_is_there(board: Board) -> None:
    board.watch.start()
    _until(lambda: board.python == ["start"])
    board.build("cat")
    _until(lambda: board.count() == 1)
    assert board.python == board.sweeps == ["start", "stop"]


def test_one_that_does_not_stay_up_gives_way_to_python_until_its_next_build(board: Board) -> None:
    board.build("exit 1")
    board.watch.start()
    _until(lambda: board.python == ["start"])
    assert board.count() == keeper.TRIES
    board.build("cat")
    _until(lambda: board.count() == keeper.TRIES + 1)
    assert board.python == ["start", "stop"]
