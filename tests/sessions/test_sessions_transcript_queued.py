"""A prompt kuhy typed while a turn ran shows in the transcript (sessions/transcript_records.py).

kuhy, 2026-12-16: "it usually does NOT show what I send if claude is in the middle of thinking or executing
something". Claude Code takes such a message in at the turn's next step and writes it only as a human's
`queued_command` attachment, never as a user record (1a0b134a-0, session 685217a8: both messages about the
mobile app were read by Claude and missing from the drawer).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import sessfix as fx
from contract_lib import validate
from todoimpl.sessions import transcript

TS = "2026-12-15T21:42:02.746Z"


def _say(text: str) -> dict[str, Any]:
    return fx.assistant(text, "2026-12-15T21:41:52.773Z")


def _queued(prompt: object, *, origin: str = "human", sidechain: bool = False) -> dict[str, Any]:
    held = {
        "type": "queued_command",
        "prompt": prompt,
        "commandMode": "prompt",
        "origin": {"kind": origin},
        "humanTurn": origin == "human",
    }
    return {"type": "attachment", "isSidechain": sidechain, "attachment": held, "sessionId": fx.SID, "timestamp": TS}


def _queue(operation: str, content: str) -> dict[str, Any]:
    return {"type": "queue-operation", "operation": operation, "sessionId": fx.SID, "content": content}


def _page(path: Path, **offset: int) -> dict[str, Any]:
    found = transcript.page(path, offset.get("before"), offset.get("after"))
    validate("sessions", {"id": fx.SID, **found, "running": False}, "transcript")
    return found


def _write(sysroot: Path, records: list[dict[str, Any]]) -> Path:
    return fx.write(fx.projects_dir(sysroot), records)


def _turn(*mid: dict[str, Any]) -> list[dict[str, Any]]:
    return [fx.user("build matchfetch", "2026-12-15T21:37:22.189Z"), _say("Writing the helper."), *mid, _say("Done.")]


def test_a_prompt_taken_in_mid_turn_is_a_prompt_once(sysroot: Path) -> None:
    text = "can you also make a mobile app of the coach"
    path = _write(sysroot, _turn(_queue("enqueue", text), _queue("remove", text), _queued(text)))
    entries = _page(path)["entries"]
    assert [(e["kind"], e["text"]) for e in entries] == [
        ("prompt", "build matchfetch"),
        ("reply", "Writing the helper."),
        ("prompt", text),
        ("reply", "Done."),
    ]
    assert entries[2]["ts"] == TS


def test_the_poll_after_the_send_brings_it(sysroot: Path) -> None:
    """The drawer's `after` poll is how kuhy sees his message appear while the turn runs."""
    start = _write(sysroot, _turn())
    end = _page(start)["end"]
    path = _write(sysroot, [*_turn(), _queued("use flutter for both")])
    assert [(e["kind"], e["text"]) for e in _page(path, after=end)["entries"]] == [("prompt", "use flutter for both")]


def test_a_pasted_prompt_with_an_image_keeps_its_text_and_marks_the_image(sysroot: Path) -> None:
    blocks = [{"type": "text", "text": "look at this"}, {"type": "image", "source": {"type": "base64", "data": "x"}}]
    assert [e["text"] for e in _page(_write(sysroot, _turn(_queued(blocks))))["entries"]][2] == "look at this"
    only_image = [blocks[1]]
    assert [e["text"] for e in _page(_write(sysroot, _turn(_queued(only_image))))["entries"]][2] == "[image]"


def test_what_is_still_waiting_and_what_no_human_typed_is_no_prompt(sysroot: Path) -> None:
    """An enqueue alone is not taken in yet (it may be pulled back); a sub-agent's or a peer's is not his."""
    records = _turn(
        _queue("enqueue", "still waiting"),
        _queued("from a peer", origin="peer"),
        _queued("a sub-agent's", sidechain=True),
        {"type": "attachment", "attachment": {"type": "queued_command"}, "sessionId": fx.SID},
    )
    assert [e["kind"] for e in _page(_write(sysroot, records))["entries"]] == ["prompt", "reply", "reply"]


def test_a_broken_line_naming_a_queued_human_prompt_is_skipped(sysroot: Path) -> None:
    path = _write(sysroot, _turn())
    with path.open("a", encoding="utf-8") as out:
        out.write('{"type":"attachment","attachment":{"type":"queued_command","origin":{"kind":"human"}\n')
    assert [e["kind"] for e in _page(path)["entries"]] == ["prompt", "reply", "reply"]
