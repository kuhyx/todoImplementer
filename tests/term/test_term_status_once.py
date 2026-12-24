"""A resting session's transcript is parsed once, not on every 3 s watch (term/lastturn.py `once`)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from todoimpl.term import lastturn

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _said(text: str) -> str:
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}) + "\n"


def test_a_transcript_is_parsed_again_only_when_it_grew(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "s.jsonl"
    path.write_text(_said("one"))
    reads: list[object] = []
    real = lastturn._records
    monkeypatch.setattr(lastturn, "_records", lambda p: reads.append(p) or real(p))
    assert [lastturn.last_reply(str(path)), lastturn.last_reply(str(path))] == ["one", "one"]
    assert len(reads) == 1
    with path.open("a") as out:
        out.write(_said("two and more"))
    assert lastturn.last_reply(str(path)) == "two and more"
