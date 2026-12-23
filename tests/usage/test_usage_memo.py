"""T1910: /api/usage read every stream of every run on each request (340k events, 10 s under load)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from todoimpl.usage import cost, events, summary, usage_summary

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    import pytest


def test_t1910_an_unchanged_stream_is_read_once_across_requests(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    write_stream: Callable[..., Path],
    rate: Callable[..., dict[str, Any]],
    result: Callable[..., dict[str, Any]],
) -> None:
    read: list[Path] = []
    real = events.iter_events

    def counting(path: Path, needle: bytes = b"") -> Any:
        read.append(path)
        return real(path, needle)

    monkeypatch.setattr(cost, "iter_events", counting)
    monkeypatch.setattr(summary, "iter_events", counting)
    run = tmp_path / "abcd1234-0"
    write_stream(run, "plan", [rate(), result(0.25, "s-a")])
    first = usage_summary(tmp_path, now=1.0)
    reads = len(read)
    assert reads == 2  # one pass for the costs, one for the rate limits
    assert usage_summary(tmp_path, now=1.0) == first
    assert len(read) == reads
    write_stream(run, "plan", [rate(), result(0.25, "s-a"), result(0.5, "s-b")])
    assert usage_summary(tmp_path, now=1.0)["cost"]["total_usd"] == 0.75  # the file changed: read again
    assert len(read) == reads + 2


def test_the_memo_is_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(events, "MEMO_MAX", 1)
    one, two = tmp_path / "1", tmp_path / "2"
    one.write_text("a")
    two.write_text("b")
    assert events.per_file("t", one, lambda p: p.read_text()) == "a"
    assert events.per_file("t", two, lambda p: p.read_text()) == "b"
    assert len(events._MEMO) == 1


def test_t2689_a_full_memo_drops_gone_files_then_the_least_recently_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(events, "MEMO_MAX", 2)
    monkeypatch.setattr(events, "_MEMO", {})
    one, two, three, four = (tmp_path / name for name in ("1", "2", "3", "4"))
    for path in (one, two, three, four):
        path.write_text(path.name)
    read: list[str] = []

    def fold(path: Path) -> str:
        read.append(path.name)
        return path.read_text()

    events.per_file("t", one, fold)
    events.per_file("t", two, fold)
    one.unlink()
    events.per_file("t", three, fold)  # full: the gone file makes room, the live one stays
    events.per_file("t", two, fold)
    assert read == ["1", "2", "3"]
    events.per_file("t", two, fold)  # 2 is now the most recently used
    events.per_file("t", four, fold)  # full again: 3 goes, not 2
    events.per_file("t", two, fold)
    assert read == ["1", "2", "3", "4"]
    assert {key[1].name for key in events._MEMO} == {"2", "4"}


def test_a_restart_reads_no_finished_stream_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = tmp_path / "abcd1234-0"
    run.mkdir()
    stream = run / "build.stream.jsonl"
    stream.write_text('{"type":"result","session_id":"s","total_cost_usd":1.5}\n', encoding="utf-8")
    monkeypatch.setattr(events, "SAVE_MISSES", 1)
    first = summary.usage_summary(tmp_path, 1.0)
    monkeypatch.setattr(events, "_MEMO", {})  # what a restart loses
    monkeypatch.setattr(events, "_restored", set())
    monkeypatch.setattr(cost, "iter_events", lambda *_: pytest.fail("a finished stream was read again"))
    monkeypatch.setattr(summary, "iter_events", lambda *_: pytest.fail("a finished stream was read again"))
    assert summary.usage_summary(tmp_path, 1.0) == first
    assert first["cost"]["total_usd"] == 1.5


def test_a_broken_memo_file_is_a_cold_start(tmp_path: Path) -> None:
    (tmp_path / events.STORE).write_text("[[1,2", encoding="utf-8")
    events.restore(tmp_path)
    assert summary.usage_summary(tmp_path, 1.0)["cost"]["total_usd"] == 0


def test_the_needle_picks_whole_lines_and_skips_torn_ones(tmp_path: Path) -> None:
    path = tmp_path / "a.stream.jsonl"
    path.write_text('{"a":1}\n{"k":2,"b":"x"}\n\n{"k":3}\n[4]\n{"k":5', encoding="utf-8")
    assert list(events.iter_events(path, b'"k"')) == [{"k": 2, "b": "x"}, {"k": 3}]
    assert list(events.iter_events(path)) == [{"a": 1}, {"k": 2, "b": "x"}, {"k": 3}]
