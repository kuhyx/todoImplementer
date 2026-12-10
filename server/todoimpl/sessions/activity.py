"""What one manual session's tools did, read from its transcript with no model: jobs, units, pushes, unfixed errors.

Transcripts reach 65 MB, so the file is memory-mapped and only lines holding one of a few raw-byte needles are
parsed. The read is incremental: an entry remembers the offset of the last complete line it handled, and the next
load reads only the bytes written since. Facts carry no live state (that is `state.py`'s probes): a background job is
"ended" only when a ``<task-notification>`` said so, the rest is asked of the box.
"""

from __future__ import annotations

import json
import mmap
import re
import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["Facts", "Job", "Push", "Reader", "UnfixedError", "classify_error"]

TEXT_CHARS = 400
COMMAND_CHARS = 160
# Raw-byte needles: a line without one of these is never parsed.
_NEEDLES = (
    b'"backgroundTaskId"',
    b"<task-notification>",
    b"Running as unit",
    b'"is_error":true',
    b'"isApiErrorMessage":true',
    b" -> ",
)
_NOTIFY = re.compile(rb"<task-id>(\w+)</task-id>.*?<status>(\w+)</status>", re.DOTALL)
_UNIT = re.compile(r"Running as unit:\s*([A-Za-z0-9_.@:\\-]+?)(?:;|\s|$)")
_UPDATE = re.compile(r"^[ +]*[0-9a-f]{7,40}\.\.\.?([0-9a-f]{7,40})\s+\S+\s+->\s+(\S+)", re.MULTILINE)
_NEW = re.compile(r"^\s*\*\s+\[new (?:branch|tag)\]\s+\S+\s+->\s+(\S+)", re.MULTILINE)
_REMOTE = re.compile(
    r"^To\s+(?:https://(?:[^@/\s]+@)?github\.com/|ssh://git@github\.com/|(?:git@)?github\.com:)([\w.-]+/[\w.-]+?)(?:\.git)?/?\s*$",
    re.MULTILINE,
)
_BILLING = re.compile(
    r"credit balance|billing|quota|insufficient (?:funds|credit)|payment required", re.IGNORECASE
)
_DENIED = re.compile(
    r"^Permission (?:to use|for this) .*(?:has been )?denied|^The user doesn't want to proceed",
    re.IGNORECASE | re.DOTALL,
)
_ARCHIVED = re.compile(
    r"repository (?:was|is) archived|archived so it is read-only|is archived and read-only", re.IGNORECASE
)
_TOOL_USE_ID = re.compile(rb'"id":"(toolu_\w+)"')
_JOBS_KEPT = 30
_ERRORS_KEPT = 30


@dataclass(slots=True)
class Job:
    """One background command; `ended` is the notification's status word, None while no notification came."""

    id: str
    output: str
    command: str
    ts: str
    ended: str | None = None


@dataclass(slots=True)
class Push:
    """One successful ``git push`` of a branch: the (maybe short) new commit, the repo when the push said so."""

    sha: str
    branch: str
    repo: str | None
    cwd: str
    ts: str


@dataclass(slots=True)
class UnfixedError:
    """A tool error of a kind kuhy must see (billing, permission denial, archived repo)."""

    kind: str
    text: str
    tool: str
    ts: str
    command: str = ""
    at: int = 0
    fixed: bool = False


@dataclass(slots=True)
class Facts:
    """Everything one transcript has told so far."""

    cwd: str = ""
    jobs: dict[str, Job] = field(default_factory=dict)
    units: dict[str, str] = field(default_factory=dict)
    pushes: list[Push] = field(default_factory=list)
    errors: list[UnfixedError] = field(default_factory=list)


@dataclass(slots=True)
class _Entry:
    """The cache record of one transcript: how far it was read and what it said."""

    offset: int = 0
    facts: Facts = field(default_factory=Facts)


def classify_error(text: str, *, denial_kind: bool = False) -> str | None:
    """Return `billing`, `permission` or `archived` for an error's text, None for any other error."""
    if _ARCHIVED.search(text):
        return "archived"
    if denial_kind or _DENIED.search(text):
        return "permission"
    if _BILLING.search(text):
        return "billing"
    return None


def _text(content: Any) -> str:
    """Flatten a tool_result's content (a string or a list of text blocks)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return ""


def _results(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the tool_result blocks of a user record."""
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    return [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"]


def _line_at(mm: mmap.mmap, pos: int) -> tuple[int, int]:
    """Return the (start, end) of the line holding byte `pos`."""
    start = mm.rfind(b"\n", 0, pos) + 1
    end = mm.find(b"\n", pos)
    return start, len(mm) if end < 0 else end


def _tool_use(mm: mmap.mmap, tool_use_id: str, before: int) -> tuple[str, dict[str, Any]]:
    """Find the tool_use block of an id behind `before`: (tool name, input), ("", {}) when not found."""
    hit = mm.rfind(f'"id":"{tool_use_id}"'.encode(), 0, before)
    if hit < 0:
        return "", {}
    start, end = _line_at(mm, hit)
    try:
        record = json.loads(mm[start:end])
    except ValueError:
        return "", {}
    message = record.get("message") if isinstance(record, dict) else None
    for block in (message.get("content") if isinstance(message, dict) else None) or []:
        if isinstance(block, dict) and block.get("id") == tool_use_id:
            tool_input = block.get("input")
            return str(block.get("name", "")), tool_input if isinstance(tool_input, dict) else {}
    return "", {}


def _succeeded_later(mm: mmap.mmap, error: UnfixedError) -> bool:
    """True when the same tool call (same command) ran again after the error and its result was not an error."""
    if not error.command:
        return False
    needle = json.dumps(error.command, ensure_ascii=False)[1:-1].encode()
    pos = mm.find(b'"command":"' + needle + b'"', error.at + 1)
    while pos >= 0:
        start, end = _line_at(mm, pos)
        ident = _TOOL_USE_ID.search(mm[start:end])
        if ident is not None:
            found = mm.find(b'"tool_use_id":"' + ident.group(1) + b'"', end)
            if found >= 0:
                s, e = _line_at(mm, found)
                if b'"is_error":true' not in mm[s:e]:
                    return True
        pos = mm.find(b'"command":"' + needle + b'"', end)
    return False


class Reader:
    """A process-wide cache `transcript path -> Facts`, advanced by the bytes appended since the last load."""

    def __init__(self) -> None:
        """Start empty; the first read of a path is the cold one."""
        self._entries: dict[str, _Entry] = {}
        self._lock = threading.Lock()
        self.bytes_read = 0

    def facts(self, path: Path) -> Facts:
        """Return the facts of one transcript, reading only what it gained since the last call."""
        key = str(path)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                entry = self._entries[key] = _Entry()
            try:
                self._advance(path, entry)
            except OSError, ValueError:
                pass
            return entry.facts

    def forget_except(self, keep: set[str]) -> None:
        """Drop every cached transcript not in `keep` (sessions that left the window)."""
        with self._lock:
            for gone in self._entries.keys() - keep:
                del self._entries[gone]

    def _advance(self, path: Path, entry: _Entry) -> None:
        with path.open("rb") as handle:
            size = path.stat().st_size
            if size == 0:
                return
            with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                if size < entry.offset:
                    entry.offset, entry.facts = 0, Facts()
                # Only whole lines: a half-written last line waits for the next load.
                stop = mm.rfind(b"\n", 0, len(mm)) + 1
                if stop <= entry.offset:
                    return
                self.bytes_read += stop - entry.offset
                self._scan(mm, entry, stop)
                entry.offset = stop
                self._settle(mm, entry.facts)

    def _scan(self, mm: mmap.mmap, entry: _Entry, stop: int) -> None:
        starts: set[int] = set()
        for needle in _NEEDLES:
            pos = mm.find(needle, entry.offset, stop)
            while pos >= 0:
                start = mm.rfind(b"\n", 0, pos) + 1
                starts.add(start)
                nxt = mm.find(b"\n", pos, stop)
                pos = mm.find(needle, (nxt if nxt >= 0 else stop) + 1, stop)
        for start in sorted(starts):
            line = mm[start : mm.find(b"\n", start, stop)]
            _line(mm, entry.facts, line, start)

    @staticmethod
    def _settle(mm: mmap.mmap, facts: Facts) -> None:
        """Recheck, on every load, which errors a later call has fixed; keep the newest few."""
        for error in facts.errors:
            if not error.fixed:
                error.fixed = _succeeded_later(mm, error)
        del facts.errors[:-_ERRORS_KEPT]


def _line(mm: mmap.mmap, facts: Facts, line: bytes, at: int) -> None:
    """Fold one needle line into the facts."""
    if b"<task-notification>" in line:
        for task, status in _NOTIFY.findall(line):
            job = facts.jobs.get(task.decode())
            if job is not None:
                job.ended = status.decode()
    try:
        record = json.loads(line)
    except ValueError:
        return
    if not isinstance(record, dict):
        return
    facts.cwd = facts.cwd or str(record.get("cwd") or "")
    ts = str(record.get("timestamp") or "")
    if record.get("isApiErrorMessage") is True:
        _api_error(facts, record, ts, at)
        return
    if record.get("type") != "user":
        return
    detail = record.get("toolUseResult")
    for block in _results(record):
        text = _text(block.get("content"))
        _result(mm, facts, block, text, (detail, bool(record.get("toolDenialKind"))), ts, at)


def _api_error(facts: Facts, record: dict[str, Any], ts: str, at: int) -> None:
    kind = (
        "billing"
        if str(record.get("error", "")) == "billing_error"
        else classify_error(_text((record.get("message") or {}).get("content")))
    )
    if kind is not None:
        _add_error(
            facts,
            UnfixedError(
                kind, _text((record.get("message") or {}).get("content"))[:TEXT_CHARS], "api", ts, at=at
            ),
        )


def _result(
    mm: mmap.mmap, facts: Facts, block: dict[str, Any], text: str, extra: tuple[Any, bool], ts: str, at: int
) -> None:
    detail, denied = extra
    ident = str(block.get("tool_use_id", ""))
    if isinstance(detail, dict) and detail.get("backgroundTaskId"):
        _job(mm, facts, ident, detail, ts, at)
    unit = _UNIT.search(text)
    if unit is not None and not block.get("is_error"):
        facts.units.setdefault(unit.group(1), ts)
    if block.get("is_error"):
        _tool_error(mm, facts, (ident, text, denied), ts, at)
    elif "->" in text:
        _push(mm, facts, ident, text, ts, at)


def _job(mm: mmap.mmap, facts: Facts, ident: str, detail: dict[str, Any], ts: str, at: int) -> None:
    _, tool_input = _tool_use(mm, ident, at)
    command = str(tool_input.get("command") or tool_input.get("description") or "")[:COMMAND_CHARS]
    task = str(detail["backgroundTaskId"])
    facts.jobs[task] = Job(task, str(detail.get("backgroundOutputPath") or ""), command, ts)
    for old in list(facts.jobs)[:-_JOBS_KEPT]:
        del facts.jobs[old]


def _push(mm: mmap.mmap, facts: Facts, ident: str, text: str, ts: str, at: int) -> None:
    tool, tool_input = _tool_use(mm, ident, at)
    if tool != "Bash" or "git push" not in str(tool_input.get("command", "")):
        return
    remote = _REMOTE.search(text)
    repo = remote.group(1) if remote else None
    for sha, branch in _UPDATE.findall(text) + [("", b) for b in _NEW.findall(text)]:
        facts.pushes.append(Push(sha, branch, repo, facts.cwd, ts))
    del facts.pushes[:-_JOBS_KEPT]


def _tool_error(mm: mmap.mmap, facts: Facts, error: tuple[str, str, bool], ts: str, at: int) -> None:
    ident, text, denied = error
    record_kind = classify_error(text, denial_kind=denied)
    if record_kind is None:
        return
    tool, tool_input = _tool_use(mm, ident, at)
    command = str(tool_input.get("command", "")) if tool == "Bash" else ""
    _add_error(facts, UnfixedError(record_kind, text[:TEXT_CHARS], tool or "tool", ts, command, at))


def _add_error(facts: Facts, error: UnfixedError) -> None:
    """One entry per kind and text: a repeat only moves the clock and the offset forward."""
    for known in facts.errors:
        if known.kind == error.kind and known.text == error.text:
            known.ts, known.at, known.fixed = error.ts, error.at, False
            return
    facts.errors.append(error)
