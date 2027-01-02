"""The server side of peer delivery: a card with no reader takes no message."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from todoimpl.peer.pipe import FIFO, RunPipe

if TYPE_CHECKING:
    from pathlib import Path

CARD = "abcd1234-0"


def test_server_write_without_a_session_gives_none(tmp_path: Path) -> None:
    (tmp_path / CARD).mkdir()
    server = RunPipe(tmp_path)
    assert server.write(CARD, {"uuid": "x"}) is None
    (tmp_path / CARD / FIFO).write_text("a plain file is not a session")
    assert server.write(CARD, {"uuid": "x"}) is None
    assert not server.echoed(CARD, ("missing.jsonl", 0), "x")


def test_fifo_with_no_reader_is_not_written(tmp_path: Path) -> None:
    (tmp_path / CARD).mkdir()
    os.mkfifo(tmp_path / CARD / FIFO)
    assert RunPipe(tmp_path).write(CARD, {"uuid": "x"}) is None
