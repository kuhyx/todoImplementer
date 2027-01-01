"""Tests for token_audit event iteration and transcript discovery."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from todoimpl.tokens.audit import parse
from todoimpl.tokens.audit.model import ToolCall, Turn

if TYPE_CHECKING:
    from pathlib import Path


def _assistant(
    usage: dict[str, int] | None = None,
    content: list[dict[str, object]] | None = None,
    cwd: str = "/home/kuhy/demo",
    *,
    sidechain: bool = False,
) -> dict[str, object]:
    message: dict[str, object] = {"model": "claude-opus-5"}
    if usage is not None:
        message["usage"] = usage
    if content is not None:
        message["content"] = content
    return {
        "type": "assistant",
        "cwd": cwd,
        "isSidechain": sidechain,
        "message": message,
    }


def _write(tmp_path: Path, records: list[object], name: str = "sess.jsonl") -> Path:
    path = tmp_path / name
    path.write_text(
        "\n".join(json.dumps(r) if isinstance(r, dict) else str(r) for r in records),
        encoding="utf-8",
    )
    return path


def test_iter_events_preserves_order(tmp_path: Path) -> None:
    records = [
        _assistant(
            content=[
                {
                    "type": "tool_use",
                    "id": "a",
                    "name": "Read",
                    "input": {"file_path": "/i.png"},
                },
            ],
        ),
        {"message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": "xxxx"}]}},
        _assistant(usage={"output_tokens": 1}),
    ]
    kinds = [k for k, _ in parse.iter_events(_write(tmp_path, records))]
    assert kinds == ["tool", "turn"]


def test_events_carry_expected_types(tmp_path: Path) -> None:
    records = [
        _assistant(
            content=[
                {"type": "tool_use", "id": "a", "name": "Read", "input": {}},
            ],
        ),
        {"message": {"content": [{"type": "tool_result", "tool_use_id": "a"}]}},
        _assistant(usage={"output_tokens": 1}),
    ]
    events = dict(parse.iter_events(_write(tmp_path, records)))
    assert isinstance(events["tool"], ToolCall)
    assert isinstance(events["turn"], Turn)


@pytest.mark.parametrize("payload", [None, "abcdefgh"])
def test_result_tokens_handles_missing_content(payload: str | None) -> None:
    assert parse._result_tokens({"content": payload}) >= 0


def _streamed(tmp_path: Path) -> Path:
    """One message whose second tool call is written after the first one's result."""
    usage = {"input_tokens": 1, "output_tokens": 2}
    records: list[object] = []
    for call in ("a", "b"):
        use = _assistant(usage, [{"type": "tool_use", "id": call, "name": "Bash", "input": {}}])
        use["message"] |= {"id": "m1"}  # type: ignore[operator]
        result = {"type": "tool_result", "tool_use_id": call, "content": "x" * 40}
        records += [use, {"type": "user", "message": {"role": "user", "content": [result]}}]
    last = _assistant(usage, [{"type": "text", "text": "done"}])
    last["message"] |= {"id": "m2"}  # type: ignore[operator]
    return _write(tmp_path, [*records, last])


def test_a_result_between_two_blocks_does_not_end_the_message(tmp_path: Path) -> None:
    events = list(parse.iter_events(_streamed(tmp_path)))
    assert [kind for kind, _ in events] == ["turn", "tool", "tool", "turn"]
    first = events[0][1]
    assert isinstance(first, Turn)
    assert first.tool_calls == 2


def test_a_saved_request_does_not_count_its_calls_again(tmp_path: Path) -> None:
    path = _streamed(tmp_path)
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    blobs = [{"type": "api-request-blob", "message": {"content": r["message"]["content"]}} for r in lines]
    doubled = _write(tmp_path, [r for pair in zip(lines, blobs, strict=True) for r in pair], "twice.jsonl")
    assert len(parse.load_session(doubled).tools) == 2
