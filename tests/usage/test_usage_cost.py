from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.usage.events import iter_events, stream_files

if TYPE_CHECKING:
    from pathlib import Path


def test_iter_events_survives_unreadable_path(tmp_path: Path) -> None:
    bad = tmp_path / "x.stream.jsonl"
    bad.mkdir()
    assert list(iter_events(bad)) == []
    assert stream_files(tmp_path) == [bad]
