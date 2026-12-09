"""One page of a transcript (sessions/transcript.py): paging by byte offsets, cut outputs, sub-agents, no noise."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import sessfix as fx
from contract_lib import validate
from todoimpl.sessions import transcript


def _prompt(text: str, ts: str = "2026-12-08T08:00:00.000Z") -> dict[str, Any]:
    return fx.user(text, ts)


def _say(*blocks: dict[str, Any], sidechain: bool = False) -> dict[str, Any]:
    record = fx.assistant("x", "2026-12-08T08:00:01.000Z", sidechain=sidechain)
    record["message"]["content"] = list(blocks)
    record["message"]["model"] = "claude-opus-5-5"
    return record


def _text(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def _use(tool_id: str, name: str, data: dict[str, Any]) -> dict[str, Any]:
    return {"type": "tool_use", "id": tool_id, "name": name, "input": data}


def _result(tool_id: str, content: object, *, error: bool = False) -> dict[str, Any]:
    block = {"type": "tool_result", "tool_use_id": tool_id, "content": content, "is_error": error}
    return fx.user([block], "2026-12-08T08:00:02.000Z", toolUseResult={"stdout": "x"})


def _write(sysroot: Path, records: list[dict[str, Any]]) -> Path:
    return fx.write(fx.projects_dir(sysroot), records)


def _page(path: Path, **offset: int) -> dict[str, Any]:
    found = transcript.page(path, offset.get("before"), offset.get("after"))
    validate("sessions", {"id": fx.SID, **found, "running": False}, "transcript")
    return found


def test_prompts_replies_and_tools_and_nothing_else(sysroot: Path) -> None:
    records = [
        {"type": "mode", "mode": "normal", "sessionId": fx.SID},
        _prompt("fix the thing"),
        fx.user("<system-reminder>hook said hi</system-reminder>"),
        fx.user("caveat", isMeta=True),
        {"type": "system", "subtype": "stop_hook_summary", "sessionId": fx.SID},
        {"type": "attachment", "attachment": {"type": "hook_success"}, "sessionId": fx.SID},
        _say({"type": "thinking", "thinking": "secret", "signature": "s"}, _text("Looking.")),
        _say(_use("t1", "Bash", {"command": "ls -la\nsecond line", "description": ""})),
        _result("t1", "a\nb"),
        _say(_text("Done.")),
        *fx.trailer(),
    ]
    found = _page(_write(sysroot, records))
    kinds = [(e["kind"], e["text"]) for e in found["entries"]]
    assert kinds == [("prompt", "fix the thing"), ("reply", "Looking."), ("tool", "ls -la"), ("reply", "Done.")]
    tool = found["entries"][2]
    assert (tool["name"], tool["output"], tool["cut"], tool["error"]) == ("Bash", "a\nb", False, False)
    assert json.loads(tool["input"]) == {"command": "ls -la\nsecond line", "description": ""}
    assert "secret" not in json.dumps(found)
    assert (found["start"], found["more"]) == (0, False)


def test_a_long_output_is_cut_at_4000_and_an_error_says_so(sysroot: Path) -> None:
    records = [
        _prompt("go"),
        _say(_use("t1", "Read", {"file_path": "/x"})),
        _result("t1", [_text("y" * 5000)], error=True),
    ]
    (_, tool) = _page(_write(sysroot, records))["entries"]
    assert (len(tool["output"]), tool["cut"], tool["error"], tool["text"]) == (4000, True, True, "/x")


def test_a_sub_agent_is_one_row_with_its_prompt_and_final_result(sysroot: Path) -> None:
    records = [
        _prompt("go"),
        _say(_use("a1", "Agent", {"description": "Find it", "prompt": "look everywhere"})),
        _say(_text("inner work"), sidechain=True),
        fx.user("inner prompt", isSidechain=True),
        _result("a1", [_text("Found it in x.py."), _text("agentId: abc (for resuming)")]),
    ]
    entries = _page(_write(sysroot, records))["entries"]
    assert len(entries) == 2
    agent = entries[1]
    assert (agent["agent"], agent["text"], agent["input"], agent["output"]) == (
        True,
        "Find it",
        "look everywhere",
        "Found it in x.py.",
    )


def test_pages_go_back_by_offset_without_overlap(sysroot: Path) -> None:
    records = [_prompt(f"p{n}") for n in range(transcript.PAGE + 15)]
    path = _write(sysroot, records)
    newest = _page(path)
    assert len(newest["entries"]) == transcript.PAGE
    assert newest["more"] is True
    assert newest["end"] == path.stat().st_size
    older = _page(path, before=newest["start"])
    assert [e["text"] for e in older["entries"]] == [f"p{n}" for n in range(15)]
    assert (older["start"], older["more"], older["end"]) == (0, False, newest["start"])
    assert newest["entries"][0]["text"] == "p15"


def test_an_older_page_fills_a_call_whose_result_is_on_the_newer_one(sysroot: Path) -> None:
    records = [_prompt("go"), _say(_use("t9", "Bash", {"command": "make"}))]
    records += [_result("t9", "built")] + [_prompt(f"p{n}") for n in range(transcript.PAGE)]
    path = _write(sysroot, records)
    newest = _page(path)
    assert all(e["kind"] == "prompt" for e in newest["entries"])
    older = _page(path, before=newest["start"])
    assert older["entries"][-1]["output"] == "built"


def test_after_sends_what_was_appended_and_late_results(sysroot: Path) -> None:
    path = _write(sysroot, [_prompt("go"), _say(_use("t1", "Bash", {"command": "sleep 9"}))])
    first = _page(path)
    assert first["entries"][-1]["output"] is None
    with path.open("a", encoding="utf-8") as out:
        for record in (_result("t1", "slept"), _say(_text("ping"))):
            out.write(json.dumps(record, separators=(",", ":")) + "\n")
        out.write('{"type":"user","half')  # a line still being written is not served
    later = _page(path, after=first["end"])
    assert [(e["kind"], e["id"], e["output"] or e["text"]) for e in later["entries"]] == [
        ("result", "t1", "slept"),
        ("reply", None, "ping"),
    ]
    assert later["end"] < path.stat().st_size
    assert _page(path, after=later["end"])["entries"] == []


@pytest.mark.parametrize("offset", [{"before": 3}, {"after": 10**9}])
def test_an_offset_off_a_line_start_is_refused(sysroot: Path, offset: dict[str, int]) -> None:
    path = _write(sysroot, [_prompt("go"), _say(_text("ok"))])
    with pytest.raises(transcript.OffsetError):
        transcript.page(path, offset.get("before"), offset.get("after"))


def test_no_transcript_yet_is_an_empty_page() -> None:
    assert transcript.page(None) == {"entries": [], "start": 0, "end": 0, "more": False}
