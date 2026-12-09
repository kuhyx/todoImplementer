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
launch notice; its final result comes later as a `<task-notification>` naming the call's id, which fills the
row like a late tool result (the newest one wins). A tool result fills its call's row; when the call was
served on an earlier page, an `after` page sends it as a `result` entry with the call's id. A call whose
result lies past a page's end (an older page) is filled by looking ahead for its `tool_use_id`.
"""

from __future__ import annotations

import json
import mmap
import re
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
    r"\A\s*<task-notification>.*?<tool-use-id>([^<]+)</tool-use-id>.*?<status>([^<]*)</status>.*?<result>(.*)</result>",
    re.DOTALL,
)

type Entry = dict[str, Any]
type Result = tuple[str, str | None, str | None, bool]  # tool_use id, ts, output, is_error


class OffsetError(ValueError):
    """An offset that is no line boundary of this transcript (the client's page is from another file)."""


def _record(line: bytes) -> dict[str, Any] | None:
    """Parse a line only when it can be a conversation record of the main thread."""
    if line.startswith(b'{"type":"') or not any(m in line for m in _TURN_MARKERS):
        return None
    try:
        record = json.loads(line)
    except ValueError:
        return None
    if not isinstance(record, dict) or record.get("type") not in {"user", "assistant"}:
        return None
    return None if any(record.get(flag) for flag in _SKIP_FLAGS) else record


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
    """Return a tool result's text; a sub-agent's final result without the bookkeeping block after it."""
    if isinstance(content, str):
        return content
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
            parts.append(text)
        elif block.get("type") == "image":
            parts.append("[image]")
    return "\n".join(parts)


def _notice(content: object) -> tuple[str, object, bool] | None:
    """Return a background sub-agent's final result (call id, text, failed) from its task notification."""
    if not isinstance(content, str) or not (found := _NOTICE.match(content)):
        return None
    return found.group(1), found.group(3).strip(), found.group(2) not in {"completed", ""}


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
        return entries, [notice]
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


def _look_ahead(mm: mmap.mmap, end: int, wanted: dict[str, Entry]) -> None:
    """Fill the calls whose results come after the page from the lines that carry their ids.

    A background sub-agent's last task notification beats the launch notice its call got first.
    """
    for tool_id, entry in wanted.items():
        key = tool_id.encode()
        for hit in (
            mm.rfind(b"<tool-use-id>" + key + b"</tool-use-id>", end),
            mm.find(b'"tool_use_id":"' + key + b'"', end),
        ):
            record = _record(_line_at(mm, hit)) if hit >= 0 else None
            found = (
                [(content, error) for got, content, error in _parts(record)[1] if got == tool_id]
                if record
                else []
            )
            if found:
                _fill(entry, found[-1][0], error=found[-1][1])
                break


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
    open_calls: dict[str, Entry] = {}
    for entry in page:
        if entry["kind"] == "tool":
            if entry["id"] in results:
                content, error = results[entry["id"]]
                _fill(entry, content, error=error)
            if entry["id"] not in results or entry["agent"]:  # a background sub-agent's notice may come later
                open_calls[entry["id"]] = entry
    _look_ahead(mm, end, open_calls)
    return page, start


def _newer(mm: mmap.mmap, start: int, end: int) -> list[Entry]:
    """Return every entry in [start, end); results of calls served earlier come as `result` entries."""
    page: list[Entry] = []
    calls: dict[str, Entry] = {}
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
        for tool_id, content, error in found:
            if tool_id in calls:
                _fill(calls[tool_id], content, error=error)
            else:
                late = _entry("result", ts, id=tool_id)
                _fill(late, content, error=error)
                page.append(late)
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
