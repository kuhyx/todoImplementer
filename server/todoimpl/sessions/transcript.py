"""One page of a session's transcript for the phone and the page (`GET /api/sessions/<id>/transcript`).

Pages are cut on line boundaries and named by byte offsets into the JSONL file, so paging never re-reads what
the client already holds:

- no offset: the newest entries (up to `PAGE`), read backwards from the last whole line;
- `before=<start>`: the page before an earlier answer's `start` (scrolling up);
- `after=<end>`: everything written after an earlier answer's `end` (the 3 s poll while a turn runs).

Entries are what kuhy typed (`prompt`), Claude's text (`reply`) and one row per tool call (`tool`): its input
in full as JSON text, its output cut at `CUT` characters (`cut`). A sub-agent call (Agent or Task) is one row
holding its prompt and its final result. Thinking blocks, hook, meta and system records and a sub-agent's own
records (`isSidechain`) are never sent. A sub-agent run in the background answers its call at once with a
launch notice; its final result comes later and fills the row: the last one in the file wins, either a
`<task-notification>` naming the call's id or an `<agent-message from="<agentId>">` hand-back, matched to the
call through the `agentId:` line of its launch notice. Until one comes, the row says `NO_REPORT`. A notice that only points to the hand-back counts for
nothing, and a killed agent's notice (no `<result>`) gives its summary. Either message is a user record or,
when the session took it in mid-turn or never got to it, only a `queued_command` attachment or a
`queue-operation` enqueue, read as the same record. A tool result fills its call's row; when the call was
served on an earlier page, an `after` page sends it as a `result` entry with the call's id. A call whose
result lies past a page's end (an older page) is filled by looking ahead for its `tool_use_id`.
"""

from __future__ import annotations

import json
import mmap
import re
import textwrap
from typing import TYPE_CHECKING, Any, Final

from . import tags

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

PAGE: Final = 60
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
_AGENT_ID: Final = re.compile(r"^agentId: ([\w-]+)", re.MULTILINE)
_LAUNCHED: Final = "Async agent launched"
NO_REPORT: Final = "Running in the background: no report from this agent yet."
# The bookkeeping a finished sub-agent's result ends with, in the same text block as its report.
_TRAILER: Final = re.compile(
    r"\s*^agentId: [\w-]+ \(use SendMessage[^\n]*\)\s*(?:<usage>.*?</usage>\s*)?\Z", re.MULTILINE | re.DOTALL
)
_POINTER: Final = "This agent's report was delivered to you as a message from"
_HANDED: Final = "agent:"  # a hand-back's result key: _HANDED + agentId

type Entry = dict[str, Any]
type Result = tuple[str, str | None, str | None, bool]  # tool_use id, ts, output, is_error


class OffsetError(ValueError):
    """An offset that is no line boundary of this transcript (the client's page is from another file)."""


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


def _record(line: bytes) -> dict[str, Any] | None:
    """Parse a line only when it can be a conversation record of the main thread."""
    if (_AGENT_MESSAGE in line or _TASK_NOTICE in line) and (absorbed := _absorbed(line)) is not None:
        return absorbed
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


def _launched(content: object) -> str | None:
    """Return the agentId a background sub-agent's launch notice names."""
    text = _text_of(content)
    found = _AGENT_ID.search(text) if _LAUNCHED in text else None
    return found.group(1) if found else None


def _entry(kind: str, ts: str | None, text: str = "", **extra: Any) -> Entry:  # noqa: ANN401 - entry fields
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
    return _entry(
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

    It answers its call's id and, as a hand-back does, _HANDED + the agentId of each task it names: a resumed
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
    keys = [*_CALL_ID.findall(head), *(_HANDED + task for task in _TASK_ID.findall(head))]
    return [(key, text, status not in {"completed", ""}) for key in keys]


def _parts(record: dict[str, Any]) -> tuple[list[Entry], list[tuple[str, object, bool]]]:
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
                entries.append(_entry("reply", ts, str(block["text"])))
            elif block.get("type") == "tool_use":
                entries.append(_tool(block, ts))
        return entries, results
    if (notice := _notice(content)) is not None:
        return entries, notice
    if record.get("isMeta"):
        handed = _handback(record)
        return entries, [(_HANDED + handed[0], handed[1], False)] if handed else []
    for block in content if isinstance(content, list) else ():
        if isinstance(block, dict) and block.get("type") == "tool_result":
            results.append(
                (str(block.get("tool_use_id") or ""), block.get("content"), bool(block.get("is_error")))
            )
    if not results and (typed := tags.prompt_text(record)):
        entries.append(_entry("prompt", ts, typed))
    return entries, results


def _fill(entry: Entry, content: object, *, error: bool) -> None:
    """Put a result into its call's row, cut at CUT characters."""
    text = _output(content, agent=bool(entry["agent"]))
    entry.update(output=text[:CUT], cut=len(text) > CUT, error=error)


def _lines_back(mm: mmap.mmap, end: int) -> Iterator[tuple[int, bytes]]:
    """Yield (start offset, line) from `end` backwards."""
    while end > 0:
        start = mm.rfind(b"\n", 0, end - 1) + 1
        yield start, mm[start : end - 1] if mm[end - 1 : end] == b"\n" else mm[start:end]
        end = start


def _lines_forward(mm: mmap.mmap, start: int, end: int) -> Iterator[bytes]:
    """Yield the whole lines in [start, end)."""
    while start < end:
        stop = mm.find(b"\n", start, end)
        stop = end if stop < 0 else stop
        yield mm[start:stop]
        start = stop + 1


def _boundary(mm: mmap.mmap, offset: int, last: int) -> None:
    """Raise OffsetError unless `offset` starts a line at or before `last`."""
    if offset < 0 or offset > last or (offset > 0 and mm[offset - 1 : offset] != b"\n"):
        msg = f"offset {offset} is not a line start of this transcript"
        raise OffsetError(msg)


def _line_at(mm: mmap.mmap, hit: int) -> bytes:
    """Return the whole line holding offset `hit`."""
    start = mm.rfind(b"\n", 0, hit) + 1
    stop = mm.find(b"\n", hit)
    return mm[start : stop if stop >= 0 else len(mm)]


def _found(mm: mmap.mmap, hit: int, key: str) -> tuple[object, bool] | None:
    """Return the newest result `key` of the record on the line holding `hit`."""
    record = _record(_line_at(mm, hit)) if hit >= 0 else None
    found = [(content, error) for got, content, error in _parts(record)[1] if got == key] if record else []
    return found[-1] if found else None


def _result_after(mm: mmap.mmap, end: int, tool_id: str) -> tuple[object, bool] | None:
    """Return a call's tool result written after `end`."""
    return _found(mm, mm.find(b'"tool_use_id":"' + tool_id.encode() + b'"', end), tool_id)


def _newest(mm: mmap.mmap, pattern: bytes, key: str) -> tuple[int, tuple[object, bool]] | None:
    """Return (offset, result) of the last record in the file holding `pattern` and answering `key`.

    Copies of the text inside other records (request blobs, quotes) and pointer notices are passed over.
    """
    stop = len(mm)
    while (hit := mm.rfind(pattern, 0, stop)) >= 0:
        if (found := _found(mm, hit, key)) is not None:
            return hit, found
        stop = hit
    return None


def _agent_result(mm: mmap.mmap, tool_id: str) -> tuple[object, bool] | None:
    """Return a sub-agent call's final result.

    That is the latest of its last task notification (by call id or by agentId) and its agent's last
    hand-back, else its tool result (a background agent's launch notice).
    """
    key = tool_id.encode()
    start, launch = 0, None
    while launch is None and (hit := mm.find(b'"tool_use_id":"' + key + b'"', start)) >= 0:
        launch, start = _found(mm, hit, tool_id), hit + 1
    agent_id = _launched(launch[0]) if launch is not None else None
    later = [
        found
        for found in (
            _newest(mm, b"<tool-use-id>" + key + b"</tool-use-id>", tool_id),
            *(
                _newest(mm, pattern + agent_id.encode() + close, _HANDED + agent_id)
                for pattern, close in ((b'<agent-message from=\\"', b'\\"'), (b"<task-id>", b"</task-id>"))
                if agent_id
            ),
        )
        if found is not None
    ]
    return max(later, key=lambda found: found[0])[1] if later else launch


def _settle(mm: mmap.mmap, end: int, entry: Entry, results: dict[str, tuple[object, bool]]) -> None:
    """Fill a call's row from the page's results or, past the page, the file after `end`.

    A sub-agent's row is settled from the whole file, so its newest result wins wherever it lies.
    """
    got = _agent_result(mm, entry["id"]) if entry["agent"] else results.get(entry["id"])
    if got is None and not entry["agent"]:
        got = _result_after(mm, end, entry["id"])
    if got is not None:
        _fill(entry, got[0], error=got[1])


def _older(mm: mmap.mmap, end: int) -> tuple[list[Entry], int]:
    """Return the newest entries before `end` (up to PAGE, whole records) and where they start."""
    chunks: list[list[Entry]] = []
    results: dict[str, tuple[object, bool]] = {}
    count, start = 0, end
    for start, line in _lines_back(mm, end):  # noqa: B007 - `start` is the page's start after the loop
        record = _record(line)
        if record is None:
            continue
        entries, found = _parts(record)
        for tool_id, content, error in found:
            results.setdefault(tool_id, (content, error))
        if entries:
            chunks.append(entries)
            count += len(entries)
        if count >= PAGE:
            break
    else:
        start = 0
    page = [entry for chunk in reversed(chunks) for entry in chunk]
    for entry in page:
        if entry["kind"] == "tool":
            _settle(mm, end, entry, results)
    return page, start


def _call_of(mm: mmap.mmap, start: int, key: str, agents: dict[str, str]) -> str | None:
    """Return the call id a result key answers; a hand-back's call is found through its launch notice."""
    if not key.startswith(_HANDED):
        return key
    agent_id = key.removeprefix(_HANDED)
    if agent_id in agents:
        return agents[agent_id]
    hit = mm.rfind(b"agentId: " + agent_id.encode(), 0, start)
    record = _record(_line_at(mm, hit)) if hit >= 0 else None
    for tool_id, content, _ in _parts(record)[1] if record else ():
        if _launched(content) == agent_id:
            return tool_id
    return None


def _newer(mm: mmap.mmap, start: int, end: int) -> list[Entry]:
    """Return every entry in [start, end); results of calls served earlier come as `result` entries."""
    page: list[Entry] = []
    calls: dict[str, Entry] = {}
    agents: dict[str, str] = {}  # agentId -> its call's id, from launch notices on this page
    for line in _lines_forward(mm, start, end):
        record = _record(line)
        if record is None:
            continue
        entries, found = _parts(record)
        for entry in entries:
            page.append(entry)
            if entry["kind"] == "tool":
                calls[entry["id"]] = entry
        ts = record.get("timestamp") if isinstance(record.get("timestamp"), str) else None
        for got, content, error in found:
            if (tool_id := _call_of(mm, start, got, agents)) is None:
                continue
            if (agent_id := _launched(content)) is not None:
                agents[agent_id] = tool_id
            if tool_id not in calls:  # one late result per call; a newer copy of a hand-back refills it
                calls[tool_id] = _entry("result", ts, id=tool_id)
                page.append(calls[tool_id])
            _fill(calls[tool_id], content, error=error)
    return page


def page(path: Path | None, before: int | None = None, after: int | None = None) -> dict[str, Any]:
    """Return {entries, start, end, more} of one page; raise OffsetError for an offset off a line start."""
    empty = {"entries": [], "start": 0, "end": 0, "more": False}
    if path is None:
        return empty
    try:
        handle = path.open("rb")
    except OSError:
        return empty
    with handle:
        if path.stat().st_size == 0:
            if before or after:
                raise OffsetError("the transcript is empty")
            return empty
        with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            last = mm.rfind(b"\n") + 1  # a line still being written is not served yet
            if after is not None:
                _boundary(mm, after, last)
                return {"entries": _newer(mm, after, last), "start": after, "end": last, "more": after > 0}
            end = last if before is None else before
            _boundary(mm, end, last)
            entries, start = _older(mm, end)
            return {"entries": entries, "start": start, "end": end, "more": start > 0}
