"""T2661 (10c92a78-6): a free reasoning model's thinking and tool-call deltas are stream output, not quiet.

Card 5ad97967-0 (2026-12-04, free route through pi) filed 13 `stall-model` rows (quiet 61-70 s) between its tool
calls: pi streams `thinking_delta` and `toolcall_delta` events for a minute before any text, and the bridge wrote
a `stream_event` line only for `text_delta`, so the stall watch saw nothing from the model.
"""

from __future__ import annotations

import io
import json
from typing import TYPE_CHECKING, Any

import pytest
from todoimpl.runner import piargs, pistream

if TYPE_CHECKING:
    from pathlib import Path


def _turn(tmp_path: Path, *, partial: bool = True) -> tuple[pistream.Turn, io.StringIO]:
    out = io.StringIO()
    argv = ["--output-format", "stream-json", *(["--include-partial-messages"] if partial else [])]
    return pistream.Turn(piargs.parse(argv), out, tmp_path), out


def _lines(out: io.StringIO) -> list[dict[str, Any]]:
    return [json.loads(line) for line in out.getvalue().splitlines()]


@pytest.mark.parametrize(
    ("pi_type", "claude_type", "field"),
    [
        ("text_delta", "text_delta", "text"),
        ("thinking_delta", "thinking_delta", "thinking"),
        ("toolcall_delta", "input_json_delta", "partial_json"),
    ],
)
def test_t2661_every_pi_delta_is_a_stream_event(
    tmp_path: Path, pi_type: str, claude_type: str, field: str
) -> None:
    turn, out = _turn(tmp_path)
    turn.on_event(
        {"type": "message_update", "assistantMessageEvent": {"type": pi_type, "contentIndex": 2, "delta": "abc"}}
    )
    (line,) = _lines(out)
    assert line["type"] == "stream_event"
    assert line["event"] == {
        "type": "content_block_delta",
        "index": 2,
        "delta": {"type": claude_type, field: "abc"},
    }


def test_t2661_a_start_or_end_marker_writes_nothing(tmp_path: Path) -> None:
    turn, out = _turn(tmp_path)
    for kind in ("thinking_start", "thinking_end", "toolcall_start", "start", "done"):
        turn.on_event({"type": "message_update", "assistantMessageEvent": {"type": kind}})
    assert out.getvalue() == ""


def test_t2661_without_partial_messages_nothing_streams(tmp_path: Path) -> None:
    turn, out = _turn(tmp_path, partial=False)
    turn.on_event(
        {"type": "message_update", "assistantMessageEvent": {"type": "thinking_delta", "delta": "x"}}
    )
    assert out.getvalue() == ""


def test_t2661_the_stall_watch_counts_a_thinking_delta_as_the_model_writing(tmp_path: Path) -> None:
    from todoimpl.runner.stream import StreamParser

    turn, out = _turn(tmp_path)
    turn.on_event(
        {"type": "message_update", "assistantMessageEvent": {"type": "thinking_delta", "delta": "hmm"}}
    )
    parser = StreamParser()
    parser._waited = 5.0  # noqa: SLF001 - back-off announced; the model answering clears it
    parser.feed(out.getvalue().strip())
    assert parser._waited == 0.0  # noqa: SLF001
