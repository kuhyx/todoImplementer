"""One page of a transcript (sessions/transcript.py): paging by offsets, cut outputs, sub-agents, no noise."""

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
    assert kinds == [
        ("prompt", "fix the thing"),
        ("reply", "Looking."),
        ("tool", "ls -la"),
        ("reply", "Done."),
    ]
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


@pytest.mark.parametrize("as_str", [False, True])
def test_a_sub_agent_s_result_drops_the_trailer_in_its_own_text_block(sysroot: Path, as_str: bool) -> None:
    report = "Found it in x.py.\nagentId: is named in the report"
    trailer = (
        "\nagentId: a1eeb4ffdb35220d5 (use SendMessage with to: 'a1eeb4ffdb35220d5', summary: 'recap'"
        " to continue this agent)\n<usage>subagent_tokens: 9121\ntool_uses: 3\nduration_ms: 18743</usage>"
    )
    content: object = report + trailer if as_str else [_text(report + trailer)]
    records = [
        _prompt("go"),
        _say(_use("a1", "Agent", {"description": "Find it", "prompt": "look"})),
        _result("a1", content),
    ]
    assert _page(_write(sysroot, records))["entries"][1]["output"] == report


def _notice(tool_id: str, result: str, status: str = "completed") -> dict[str, Any]:
    text = (
        f"<task-notification>\n<task-id>a1b2</task-id>\n<tool-use-id>{tool_id}</tool-use-id>\n"
        f"<output-file>/tmp/a1b2.output</output-file>\n<status>{status}</status>\n"
        f'<summary>Agent "Find it" finished</summary>\n<result>{result}</result>\n</task-notification>'
    )
    return fx.user(text, "2026-12-08T08:00:03.000Z", origin={"kind": "task-notification"})


LAUNCHED = [_text("Async agent launched successfully.\nagentId: a1b2 (internal ID)")]


def test_a_background_sub_agent_shows_its_final_result_not_the_launch_notice(sysroot: Path) -> None:
    records = [
        _prompt("go"),
        _say(_use("a1", "Agent", {"description": "Find it", "prompt": "look", "run_in_background": True})),
        _result("a1", LAUNCHED),
        _say(_text("Waiting for it.")),
        _notice("a1", "first stop"),
        _notice("a1", "Found it\nin x.py."),
        _say(_text("It found it.")),
    ]
    entries = _page(_write(sysroot, records))["entries"]
    assert [e["kind"] for e in entries] == ["prompt", "tool", "reply", "reply"]
    assert (entries[1]["output"], entries[1]["error"]) == ("Found it\nin x.py.", False)


def test_a_background_sub_agent_on_an_older_page_and_a_late_notice(sysroot: Path) -> None:
    call = [
        _prompt("go"),
        _say(_use("a1", "Agent", {"description": "d", "prompt": "p"})),
        _result("a1", LAUNCHED),
    ]
    path = _write(
        sysroot, [*call, *[_prompt(f"p{n}") for n in range(transcript.PAGE)], _notice("a1", "x", "failed")]
    )
    newest = _page(path)
    older = _page(path, before=newest["start"])
    assert (older["entries"][1]["output"], older["entries"][1]["error"]) == ("x", True)
    assert not any(e["kind"] == "prompt" and "task-notification" in e["text"] for e in newest["entries"])
    fresh = _write(sysroot, call)
    first = _page(fresh)
    assert first["entries"][1]["output"] == transcript.NO_REPORT
    with fresh.open("a", encoding="utf-8") as out:
        out.write(json.dumps(_notice("a1", "done"), separators=(",", ":")) + "\n")
    late = _page(fresh, after=first["end"])
    assert [(e["kind"], e["id"], e["output"]) for e in late["entries"]] == [("result", "a1", "done")]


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


def _handback(agent_id: str, report: str) -> dict[str, Any]:
    text = (
        f'Another Claude session sent a message:\n<agent-message from="{agent_id}">\n'
        "[Subagent hand-back] The text below is the final report of a subagent. The report follows:\n"
        + "\n".join(f"  {line}" for line in report.splitlines())
        + "\n</agent-message>"
    )
    return fx.user(text, "2026-12-08T08:00:04.000Z", isMeta=True)


def _queued(agent_id: str) -> dict[str, Any]:
    text = f'<agent-message from="{agent_id}">\n[Subagent hand-back] copy\n  not this\n</agent-message>'
    return {"type": "queue-operation", "operation": "enqueue", "sessionId": fx.SID, "content": text}


def test_a_background_sub_agent_handed_back_by_agent_message_shows_that_report(sysroot: Path) -> None:
    records = [
        _prompt("go"),
        _say(_use("a1", "Agent", {"description": "Find it", "prompt": "look", "run_in_background": True})),
        _result("a1", LAUNCHED),
        _queued("a1b2"),
        _handback("zz99", "someone else"),
        _handback("a1b2", "DONE: found it\n- in x.py"),
        _say(_text("It found it.")),
    ]
    path = _write(sysroot, records)
    entries = _page(path)["entries"]
    assert [e["kind"] for e in entries] == ["prompt", "tool", "reply"]
    assert (entries[1]["output"], entries[1]["error"]) == ("DONE: found it\n- in x.py", False)


def test_a_hand_back_past_the_page_or_after_it_fills_the_row(sysroot: Path) -> None:
    call = [
        _prompt("go"),
        _say(_use("a1", "Agent", {"description": "d", "prompt": "p"})),
        _result("a1", LAUNCHED),
    ]
    path = _write(
        sysroot, [*call, *[_prompt(f"p{n}") for n in range(transcript.PAGE)], _handback("a1b2", "late")]
    )
    newest = _page(path)
    assert all(e["kind"] == "prompt" and "agent-message" not in e["text"] for e in newest["entries"])
    assert _page(path, before=newest["start"])["entries"][1]["output"] == "late"
    fresh = _write(sysroot, call)
    first = _page(fresh)
    with fresh.open("a", encoding="utf-8") as out:
        for record in (_queued("a1b2"), _handback("a1b2", "done\n  indented")):
            out.write(json.dumps(record, separators=(",", ":")) + "\n")
    late = _page(fresh, after=first["end"])
    assert [(e["kind"], e["id"], e["output"]) for e in late["entries"]] == [
        ("result", "a1", "done\n  indented")
    ]


def _absorbed(agent_id: str, report: str, *, kind: str, **extra: Any) -> dict[str, Any]:
    text = f'<agent-message from="{agent_id}">\n[Subagent hand-back] The report follows:\n  {report}\n'
    text += "</agent-message>"
    if kind == "attachment":
        held = {"type": "queued_command", "prompt": text, "commandMode": "prompt"}
        return {"type": "attachment", "isSidechain": False, "attachment": held, "sessionId": fx.SID, **extra}
    return {"type": "queue-operation", "operation": kind, "sessionId": fx.SID, "content": text, **extra}


@pytest.mark.parametrize("kind", ["attachment", "enqueue"])
def test_a_hand_back_taken_in_mid_turn_fills_the_row_from_its_queue_record(sysroot: Path, kind: str) -> None:
    """841f2032: the report is only in a queued_command attachment and queue-operation records."""
    call = [
        _prompt("go"),
        _say(_use("a1", "Agent", {"description": "Find it", "prompt": "look", "run_in_background": True})),
        _result("a1", LAUNCHED),
    ]
    path = _write(sysroot, [*call, _absorbed("a1b2", "found it", kind=kind), _say(_text("ok"))])
    entries = _page(path)["entries"]
    assert [e["kind"] for e in entries] == ["prompt", "tool", "reply"]
    assert entries[1]["output"] == "found it"
    far = _write(
        sysroot,
        [*call, *[_prompt(f"p{n}") for n in range(transcript.PAGE)], _absorbed("a1b2", "late", kind=kind)],
    )
    assert _page(far, before=_page(far)["start"])["entries"][1]["output"] == "late"
    fresh = _write(sysroot, call)
    first = _page(fresh)
    with fresh.open("a", encoding="utf-8") as out:
        out.write(json.dumps(_absorbed("a1b2", "done", kind=kind), separators=(",", ":")) + "\n")
    late = _page(fresh, after=first["end"])["entries"]
    assert [(e["kind"], e["id"], e["output"]) for e in late] == [("result", "a1", "done")]


def test_queue_records_that_are_no_hand_back_stay_out(sysroot: Path) -> None:
    """A removal, a sub-agent's own attachment and a reply quoting a hand-back change nothing."""
    quoted = 'a "queued_command" holds <agent-message from="a1b2">\nx\n</agent-message>'
    records = [
        _prompt("go"),
        _say(_use("a1", "Agent", {"description": "d", "prompt": "p", "run_in_background": True})),
        _result("a1", LAUNCHED),
        _absorbed("a1b2", "removed", kind="remove"),
        _absorbed("a1b2", "inner", kind="attachment", isSidechain=True),
        {
            "type": "queue-operation",
            "operation": "enqueue",
            "sessionId": fx.SID,
            "content": "plain queued prompt",
        },
        _say(_text(quoted)),
    ]
    entries = _page(_write(sysroot, records))["entries"]
    assert [e["kind"] for e in entries] == ["prompt", "tool", "reply"]
    assert entries[1]["output"] == transcript.NO_REPORT
    assert entries[2]["text"] == quoted


def test_a_notice_taken_in_mid_turn_or_without_a_result_fills_the_row(sysroot: Path) -> None:
    """A queued task notification counts; a killed agent's notice has no <result> and shows its summary."""
    killed = _notice("a2", "x")["message"]["content"].replace("<status>completed", "<status>killed")
    killed = killed.split("<result>")[0] + "</task-notification>"
    killed = killed.replace("<task-id>a1b2", "<task-id>c3d4")
    queued = {
        "type": "queue-operation",
        "operation": "enqueue",
        "sessionId": fx.SID,
        "content": _notice("a1", "r1")["message"]["content"],
    }
    records = [
        _prompt("go"),
        _say(_use("a1", "Agent", {"description": "d1", "prompt": "p", "run_in_background": True})),
        _result("a1", LAUNCHED),
        _say(_use("a2", "Agent", {"description": "d2", "prompt": "p", "run_in_background": True})),
        _result("a2", [_text("Async agent launched successfully.\nagentId: c3d4 (internal ID)")]),
        queued,
        {
            "type": "attachment",
            "isSidechain": False,
            "sessionId": fx.SID,
            "attachment": {"type": "queued_command", "prompt": killed},
        },
    ]
    entries = _page(_write(sysroot, records))["entries"]
    assert [(e["output"], e["error"]) for e in entries if e["kind"] == "tool"] == [
        ("r1", False),
        ('Agent "Find it" finished', True),
    ]


def _task_notice(agent_id: str, status: str, summary: str, result: str | None = None) -> dict[str, Any]:
    text = f"<task-notification>\n<task-id>{agent_id}</task-id>\n<output-file>/tmp/x.output</output-file>\n"
    text += f"<status>{status}</status>\n<summary>{summary}</summary>\n"
    text += (f"<result>{result}</result>\n" if result is not None else "") + "</task-notification>"
    return fx.user(text, "2026-12-08T08:00:05.000Z", origin={"kind": "task-notification"})


def test_a_notice_naming_only_its_task_fills_the_agent_row(sysroot: Path) -> None:
    """89f708c8: a resumed agent's notice and a 'didn't finish' one carry <task-id>, no <tool-use-id>."""
    call = [
        _prompt("go"),
        _say(_use("a1", "Agent", {"description": "d", "prompt": "p", "run_in_background": True})),
        _result("a1", LAUNCHED),
    ]
    gone = _task_notice(
        "a1b2", "stopped", "Background agent d didn't finish before the previous session ended"
    )
    entries = _page(_write(sysroot, [*call, _notice("a1", "waiting"), gone]))["entries"]
    assert [(e["output"], e["error"]) for e in entries if e["kind"] == "tool"] == [
        ("Background agent d didn't finish before the previous session ended", True)
    ]
    resumed = _task_notice("a1b2", "completed", "Agent d finished", "all done")
    far = _write(sysroot, [*call, *[_prompt(f"p{n}") for n in range(transcript.PAGE)], resumed])
    assert _page(far, before=_page(far)["start"])["entries"][1]["output"] == "all done"
    fresh = _write(sysroot, call)
    first = _page(fresh)
    with fresh.open("a", encoding="utf-8") as out:
        out.write(json.dumps(resumed, separators=(",", ":")) + "\n")
    late = _page(fresh, after=first["end"])["entries"]
    assert [(e["kind"], e["id"], e["output"]) for e in late] == [("result", "a1", "all done")]


def test_a_resumed_agent_s_notice_and_a_shared_stop_notice_reach_their_agent_rows(sysroot: Path) -> None:
    """5b647d66: a resumed agent's notice names the SendMessage call; one stop notice names two agents."""
    both = _task_notice("a1b2", "stopped", "2 background agents didn't finish")
    both["message"]["content"] = both["message"]["content"].replace(
        "<task-id>a1b2</task-id>", "<task-id>a1b2</task-id>\n<task-id>c3d4</task-id>"
    )
    resumed = _notice("s1", "resumed report")
    records = [
        _prompt("go"),
        _say(_use("a1", "Agent", {"description": "d1", "prompt": "p", "run_in_background": True})),
        _result("a1", LAUNCHED),
        _say(_use("a2", "Agent", {"description": "d2", "prompt": "p", "run_in_background": True})),
        _result("a2", [_text("Async agent launched successfully.\nagentId: c3d4 (internal ID)")]),
        both,
        _say(_use("s1", "SendMessage", {"to": "a1b2", "message": "go on"})),
        _result("s1", [_text("Resuming agent a1b2")]),
        resumed,
    ]
    rows = {e["id"]: e for e in _page(_write(sysroot, records))["entries"] if e["kind"] == "tool"}
    assert (rows["a1"]["output"], rows["a1"]["error"]) == ("resumed report", False)
    assert (rows["a2"]["output"], rows["a2"]["error"]) == ("2 background agents didn't finish", True)
