"""One page of a session's transcript for the phone and the page (`GET /api/sessions/<id>/transcript`).

Pages are cut on line boundaries and named by byte offsets into the JSONL file, so paging never re-reads what
the client already holds:

- no offset: the newest entries (up to `PAGE`), read backwards from the last whole line;
- `before=<start>`: the page before an earlier answer's `start` (scrolling up);
- `after=<end>`: everything written after an earlier answer's `end` (the 3 s poll while a turn runs).

Entries are what kuhy typed (`prompt`), Claude's text (`reply`) and one row per tool call (`tool`): its input
in full as JSON text, its output cut at `CUT` characters (`cut`). A sub-agent call (Agent or Task) is one row
holding its prompt and its final result. Thinking blocks, hook, meta and system records and a sub-agent's own
records (`isSidechain`) are never sent. A prompt typed while a turn ran is only a human's `queued_command`
attachment, written when the turn took it in, and is a prompt the same.

A sub-agent run in the background answers its call at once with a launch notice; its final result comes later
and fills the row: the last one in the file wins, either a `<task-notification>` naming the call's id or an
`<agent-message from="<agentId>">` hand-back, matched to the call through the `agentId:` line of its launch
notice. Until one comes, the row says `NO_REPORT`. A notice that only points to the hand-back counts for
nothing, and a killed agent's notice (no `<result>`) gives its summary. Either message is a user record or,
when the session took it in mid-turn or never got to it, only a `queued_command` attachment or a
`queue-operation` enqueue, read as the same record. A tool result fills its call's row; when the call was
served on an earlier page, an `after` page sends it as a `result` entry with the call's id. A call whose
result lies past a page's end (an older page) is filled by looking ahead for its `tool_use_id`.

The records themselves are read in `transcript_records.py`; this module pages the file and settles the rows.
"""

from __future__ import annotations

import mmap
from typing import TYPE_CHECKING, Any, Final

from .transcript_records import (
    CUT,
    HANDED,
    NO_REPORT,
    Entry,
    fill_row,
    launched_agent,
    make_entry,
    parse_record,
    record_parts,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

__all__ = ["CUT", "NO_REPORT", "PAGE", "OffsetError", "page"]

PAGE: Final = 60


class OffsetError(ValueError):
    """An offset that is no line boundary of this transcript (the client's page is from another file)."""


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
    record = parse_record(_line_at(mm, hit)) if hit >= 0 else None
    found = (
        [(content, error) for got, content, error in record_parts(record)[1] if got == key] if record else []
    )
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
    agent_id = launched_agent(launch[0]) if launch is not None else None
    later = [
        found
        for found in (
            _newest(mm, b"<tool-use-id>" + key + b"</tool-use-id>", tool_id),
            *(
                _newest(mm, pattern + agent_id.encode() + close, HANDED + agent_id)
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
        fill_row(entry, got[0], error=got[1])


def _older(mm: mmap.mmap, end: int) -> tuple[list[Entry], int]:
    """Return the newest entries before `end` (up to PAGE, whole records) and where they start."""
    chunks: list[list[Entry]] = []
    results: dict[str, tuple[object, bool]] = {}
    count, start = 0, end
    for start, line in _lines_back(mm, end):  # noqa: B007 - `start` is the page's start after the loop
        record = parse_record(line)
        if record is None:
            continue
        entries, found = record_parts(record)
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
    if not key.startswith(HANDED):
        return key
    agent_id = key.removeprefix(HANDED)
    if agent_id in agents:
        return agents[agent_id]
    hit = mm.rfind(b"agentId: " + agent_id.encode(), 0, start)
    record = parse_record(_line_at(mm, hit)) if hit >= 0 else None
    for tool_id, content, _ in record_parts(record)[1] if record else ():
        if launched_agent(content) == agent_id:
            return tool_id
    return None


def _newer(mm: mmap.mmap, start: int, end: int) -> list[Entry]:
    """Return every entry in [start, end); results of calls served earlier come as `result` entries."""
    page: list[Entry] = []
    calls: dict[str, Entry] = {}
    agents: dict[str, str] = {}  # agentId -> its call's id, from launch notices on this page
    for line in _lines_forward(mm, start, end):
        record = parse_record(line)
        if record is None:
            continue
        entries, found = record_parts(record)
        for entry in entries:
            page.append(entry)
            if entry["kind"] == "tool":
                calls[entry["id"]] = entry
        ts = record.get("timestamp") if isinstance(record.get("timestamp"), str) else None
        for got, content, error in found:
            if (tool_id := _call_of(mm, start, got, agents)) is None:
                continue
            if (agent_id := launched_agent(content)) is not None:
                agents[agent_id] = tool_id
            if tool_id not in calls:  # one late result per call; a newer copy of a hand-back refills it
                calls[tool_id] = make_entry("result", ts, id=tool_id)
                page.append(calls[tool_id])
            fill_row(calls[tool_id], content, error=error)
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
