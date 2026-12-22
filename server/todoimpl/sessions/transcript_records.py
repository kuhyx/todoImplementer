"""A session transcript's records as entries: prompts, replies and tool rows (part of `transcript.py`).

Split out of `transcript.py`, which pages the file and settles each call's row; this module reads one
line at a time. What counts as a record, what each entry holds and which results a record gives are
described there.
"""

from __future__ import annotations

import json
import re
import textwrap
from typing import Any, Final

from . import tags

CUT: Final = 4000
SUMMARY_CHARS: Final = 200
AGENT_TOOLS: Final = frozenset({"Agent", "Task"})
_SUMMARY_KEYS: Final = (
    "description",
    "command",
    "file_path",
    "notebook_path",
    "pattern",
    "path",
    "url",
    "query",
)
_SKIP_FLAGS: Final = ("isSidechain", "isMeta", "isCompactSummary", "isVisibleInTranscriptOnly")
_TURN_MARKERS: Final = (b'"type":"user"', b'"type":"assistant"')
_NOTICE: Final = re.compile(
    r"\A\s*<task-notification>(.*?)<status>([^<]*)</status>"
    r"(?:.*?<summary>(.*?)</summary>)?(?:.*?<result>(.*)</result>)?",
    re.DOTALL,
)
_TASK_ID: Final = re.compile(r"<task-id>([^<]+)</task-id>")
_CALL_ID: Final = re.compile(r"<tool-use-id>([^<]+)</tool-use-id>")

_HANDBACK: Final = re.compile(
    r'<agent-message from="([^"<>]+)">\n(?:\[Subagent hand-back\][^\n]*\n)?(.*?)\n?</agent-message>',
    re.DOTALL,
)
_AGENT_MESSAGE: Final = b"<agent-message from="
_TASK_NOTICE: Final = b"<task-notification>"
_QUEUED: Final = b'"type":"queued_command"'
_QUEUED_HUMAN: Final = b'"origin":{"kind":"human"}'
_AGENT_ID: Final = re.compile(r"^agentId: ([\w-]+)", re.MULTILINE)
_LAUNCHED: Final = "Async agent launched"
NO_REPORT: Final = "Running in the background: no report from this agent yet."
# The bookkeeping a finished sub-agent's result ends with, in the same text block as its report.
_TRAILER: Final = re.compile(
    r"\s*^agentId: [\w-]+ \(use SendMessage[^\n]*\)\s*(?:<usage>.*?</usage>\s*)?\Z", re.MULTILINE | re.DOTALL
)
_POINTER: Final = "This agent's report was delivered to you as a message from"
HANDED: Final = "agent:"  # a hand-back's result key: HANDED + agentId

type Entry = dict[str, Any]
type Result = tuple[str, str | None, str | None, bool]  # tool_use id, ts, output, is_error


def _absorbed(line: bytes) -> dict[str, Any] | None:
    """Return a hand-back or task notification held by a queued_command attachment or a queue enqueue.

    It comes back as the meta user record the session writes when it takes such a message in between turns.
    """
    try:
        record = json.loads(line)
    except ValueError:
        return None
    if not isinstance(record, dict) or record.get("isSidechain"):
        return None
    attachment = record.get("attachment")
    if record.get("type") == "attachment" and isinstance(attachment, dict):
        text = attachment.get("prompt") if attachment.get("type") == "queued_command" else None
    elif record.get("type") == "queue-operation" and record.get("operation") == "enqueue":
        text = record.get("content")
    else:
        return None
    meta = {
        "type": "user",
        "isMeta": True,
        "timestamp": record.get("timestamp"),
        "message": {"content": text},
    }
    if not isinstance(text, str) or (not _notice(text) and _handback(meta) is None):
        return None
    return meta


def _typed_mid_turn(line: bytes) -> dict[str, Any] | None:
    """Return what kuhy typed while a turn ran, as the user record of a prompt.

    Claude Code takes such a message in at the turn's next step and writes it only as a `queued_command`
    attachment from a human, never as a user record (kuhy, 2026-12-16: "it usually does NOT show what I send
    if claude is in the middle of thinking or executing something").
    """
    try:
        record = json.loads(line)
    except ValueError:
        return None
    attachment = record.get("attachment") if isinstance(record, dict) else None
    if (
        not isinstance(attachment, dict)
        or record.get("type") != "attachment"
        or record.get("isSidechain")
        or attachment.get("type") != "queued_command"
        or (attachment.get("origin") or {}).get("kind") != "human"
    ):
        return None
    return {
        "type": "user",
        "timestamp": record.get("timestamp"),
        "message": {"content": attachment.get("prompt")},
    }


def parse_record(line: bytes) -> dict[str, Any] | None:
    """Parse a line only when it can be a conversation record of the main thread."""
    typed = _typed_mid_turn(line) if _QUEUED_HUMAN in line and _QUEUED in line else None
    if typed is None and (_AGENT_MESSAGE in line or _TASK_NOTICE in line):
        typed = _absorbed(line)
    if typed is not None:
        return typed
    if line.startswith(b'{"type":"') or not any(m in line for m in _TURN_MARKERS):
        return None
    try:
        record = json.loads(line)
    except ValueError:
        return None
    if not isinstance(record, dict) or record.get("type") not in {"user", "assistant"}:
        return None
    flags = [flag for flag in _SKIP_FLAGS if record.get(flag)]
    if flags == ["isMeta"] and _handback(record) is not None:
        return record
    return None if flags else record


def _text_of(content: object) -> str:
    """Return a message's text: the string itself or its text blocks joined."""
    if isinstance(content, str):
        return content
    blocks = content if isinstance(content, list) else ()
    return "\n".join(str(b.get("text")) for b in blocks if isinstance(b, dict) and b.get("type") == "text")


def _handback(record: dict[str, Any]) -> tuple[str, str] | None:
    """Return (agentId, final report) of a background sub-agent's hand-back record."""
    message = record.get("message")
    if record.get("type") != "user" or not isinstance(message, dict):
        return None
    found = _HANDBACK.search(_text_of(message.get("content")))
    return (found.group(1), textwrap.dedent(found.group(2)).strip()) if found else None


def launched_agent(content: object) -> str | None:
    """Return the agentId a background sub-agent's launch notice names."""
    text = _text_of(content)
    found = _AGENT_ID.search(text) if _LAUNCHED in text else None
    return found.group(1) if found else None


def make_entry(kind: str, ts: str | None, text: str = "", **extra: Any) -> Entry:  # noqa: ANN401 - entry fields
    """Return one entry with every contract field set."""
    base: Entry = {
        "kind": kind,
        "id": None,
        "ts": ts,
        "text": text,
        "name": None,
        "agent": False,
        "input": None,
        "output": None,
        "cut": False,
        "error": False,
    }
    return base | extra


def _summary(name: str, data: object) -> str:
    """Return a tool call's one-line summary: its most telling argument's first line."""
    if isinstance(data, dict):
        for key in _SUMMARY_KEYS:
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip().splitlines()[0][:SUMMARY_CHARS]
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        return text[:SUMMARY_CHARS] if text != "{}" else name
    return name


def _tool(block: dict[str, Any], ts: str | None) -> Entry:
    """Return the row of one tool_use block (no output yet)."""
    name = str(block.get("name") or "tool")
    data = block.get("input")
    agent = name in AGENT_TOOLS
    if agent and isinstance(data, dict) and isinstance(data.get("prompt"), str):
        given: str = data["prompt"]
    else:
        given = json.dumps(data if data is not None else {}, ensure_ascii=False, indent=1)
    return make_entry(
        "tool", ts, _summary(name, data), id=str(block.get("id") or ""), name=name, agent=agent, input=given
    )


def _output(content: object, *, agent: bool) -> str:
    """Return a tool result's text; a sub-agent's final result without the bookkeeping block after it.

    A background sub-agent's launch notice says only that it started, so its row says no report came yet:
    the agent still runs, or it was killed before it answered.
    """
    if agent and _LAUNCHED in _text_of(content):
        return NO_REPORT  # the launch notice is internal bookkeeping: never shown as the agent's result
    if isinstance(content, str):
        return _TRAILER.sub("", content) if agent else content
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            text: str = block["text"]
            if agent and text.lstrip().startswith("agentId:"):
                continue
            parts.append(_TRAILER.sub("", text) if agent else text)
        elif block.get("type") == "image":
            parts.append("[image]")
    return "\n".join(parts)


def _notice(content: object) -> list[tuple[str, object, bool]] | None:
    """Return a task notification's results (key, text, failed), or None for no notification.

    It answers its call's id and, as a hand-back does, HANDED + the agentId of each task it names: a resumed
    agent's notice names the SendMessage call, not the Agent call, and one notice may name every agent that
    didn't finish before its session ended. A notice with no result (a killed or stopped agent) gives its
    summary, or else its status. A notice that only points to the agent's hand-back answers nothing.
    """
    if not isinstance(content, str) or not (found := _NOTICE.match(content)):
        return None
    head, status, summary, result = found.groups()
    text = (result if result is not None else summary or status).strip()
    if _POINTER in text:
        return []
    keys = [*_CALL_ID.findall(head), *(HANDED + task for task in _TASK_ID.findall(head))]
    return [(key, text, status not in {"completed", ""}) for key in keys]


def record_parts(record: dict[str, Any]) -> tuple[list[Entry], list[tuple[str, object, bool]]]:
    """Return a record's entries and its tool results (id, content, is_error)."""
    ts = record.get("timestamp") if isinstance(record.get("timestamp"), str) else None
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    entries: list[Entry] = []
    results: list[tuple[str, object, bool]] = []
    if record["type"] == "assistant":
        for block in content if isinstance(content, list) else ():
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text" and str(block.get("text") or "").strip():
                entries.append(make_entry("reply", ts, str(block["text"])))
            elif block.get("type") == "thinking" and str(block.get("thinking") or "").strip():  # most are empty
                entries.append(make_entry("thinking", ts, str(block["thinking"])))
            elif block.get("type") == "tool_use":
                entries.append(_tool(block, ts))
        return entries, results
    if (notice := _notice(content)) is not None:
        return entries, notice
    if record.get("isMeta"):
        handed = _handback(record)
        return entries, [(HANDED + handed[0], handed[1], False)] if handed else []
    for block in content if isinstance(content, list) else ():
        if isinstance(block, dict) and block.get("type") == "tool_result":
            results.append(
                (str(block.get("tool_use_id") or ""), block.get("content"), bool(block.get("is_error")))
            )
    if not results and (typed := tags.prompt_text(record)):
        entries.append(make_entry("prompt", ts, typed))
    return entries, results


def fill_row(entry: Entry, content: object, *, error: bool) -> None:
    """Put a result into its call's row, cut at CUT characters."""
    text = _output(content, agent=bool(entry["agent"]))
    entry.update(output=text[:CUT], cut=len(text) > CUT, error=error)
