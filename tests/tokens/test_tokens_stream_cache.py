"""A run's stream is read once, then only what was appended (todoimpl/tokens/stream_cache.py)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from todoimpl.tokens.stream_cache import StreamCache

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _result(sid: str) -> str:
    return json.dumps({"type": "result", "session_id": sid}) + "\n"


def test_an_unchanged_stream_is_not_opened_again_even_after_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stream, store = tmp_path / "a.stream.jsonl", tmp_path / "kept" / "streams.json"
    stream.write_text('{"type":"system"}\n"result" torn\n["result"]\n' + _result("s1") + _result("s1"))
    cache = StreamCache(store)
    assert cache.sessions(stream) == ["s1"]
    cache.save()
    reloaded = StreamCache(store)

    def opened(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("opened")

    monkeypatch.setattr(type(stream), "open", opened)
    assert cache.sessions(stream) == ["s1"]
    assert reloaded.sessions(stream) == ["s1"]


def test_appended_lines_are_read_and_a_half_written_one_again(tmp_path: Path) -> None:
    stream, store = tmp_path / "a.stream.jsonl", tmp_path / "streams.json"
    cache = StreamCache(store)
    stream.write_text(_result("s1") + _result("s2")[:-10])
    assert cache.sessions(stream) == ["s1"]
    with stream.open("a") as handle:
        handle.write(_result("s2")[-10:] + _result("s3"))
    assert cache.sessions(stream) == ["s1", "s2", "s3"]
    stream.write_text(_result("s4"))  # shorter: read from the start
    assert cache.sessions(stream) == ["s4"]


def test_a_broken_index_is_empty_and_nothing_new_is_not_saved(tmp_path: Path) -> None:
    store = tmp_path / "streams.json"
    store.write_text("{torn")
    StreamCache(store).save()
    assert store.read_text() == "{torn"
