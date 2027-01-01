"""The step a running session is on: the line of its card in Running (d169c86d-0, DOCS-term-status.md).

kuhy opened running cards only to see how far they were. Claude Code's task list is off on this PC, so the
board's system text (`TOLD`) has a session open each step of its plan with a line `Step 3/7: running tests`. The
newest one since his last prompt is the step; a session without one (his own, or before its plan) shows its last
tool call. The board asks each second, so the transcript is read on from where the last read stopped.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .lastturn import FEEDBACK, TAIL, typed

TOLD = (
    "kuhy's board shows on this card the step you are on, read from your own text. When the work takes more than "
    "one step, plan the steps first. Then open each one with a line of its own, in the same message as its first "
    "tool call: `Step 3/7: running tests` (the step, how many there are, at most 6 plain words). Count again when "
    "the plan changes."
)
STEP = re.compile(r"^[\s*_#>`-]*Step\s+(\d{1,2})\s*/\s*(\d{1,2})\b[\s*_`]*[:.–-]?[ \t]*(.*)$", re.MULTILINE | re.IGNORECASE)
CD = re.compile(r"^cd\s+\S+\s*(?:;|&&|\n)\s*")  # a tile has no room for the folder before the command itself
TEXT = 80  # characters of the line: a tile shows about 30
KEPT = 512  # transcripts remembered
BOARD = "(board)"  # how the board's own prompts start (term/revive.py): the work goes on, and so does its plan
QUIET = frozenset({"ToolSearch", "TaskStop", "TaskOutput", "ListAgents", "ReadNotifications"})  # no work by themselves
FILES = {"Read": "Reading", "Edit": "Editing", "Write": "Writing", "NotebookEdit": "Editing"}


@dataclass(slots=True)
class _Seen:
    """What one transcript has said, up to byte `offset`."""

    offset: int = 0
    plan: tuple[int, int, str] | None = None
    action: str = ""


_SEEN: dict[str, _Seen] = {}
_LOCK = threading.Lock()


def of(transcript: str | None) -> dict[str, Any] | None:
    """Return the contract's `step` of a session: its plan's step, else its last action; None when it has none."""
    if not transcript:
        return None
    with _LOCK:
        if transcript not in _SEEN and len(_SEEN) >= KEPT:
            _SEEN.clear()
        seen = _SEEN.setdefault(transcript, _Seen())
        try:
            _advance(Path(transcript), seen)
        except OSError:
            return None
        plan, action = seen.plan, seen.action
    if plan is not None:
        return {"n": plan[0], "of": plan[1], "text": plan[2] or action or "working"}
    return {"text": action} if action else None


def _advance(path: Path, seen: _Seen) -> None:
    size = path.stat().st_size
    if size < seen.offset:  # written anew
        seen.offset, seen.plan, seen.action = 0, None, ""
    if size == seen.offset:
        return
    start = max(seen.offset, size - TAIL)
    with path.open("rb") as handle:
        handle.seek(start)
        raw = handle.read(size - start)
    whole = raw.rfind(b"\n") + 1  # a half-written last line waits for the next read
    for line in raw[:whole].split(b"\n"):
        # a cut first line never parses; a tool's result says nothing here and can hold a picture
        if b'"type":"assistant"' in line or (b'"type":"user"' in line and b'"tool_result"' not in line):
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict) and not rec.get("isSidechain"):
                _fold(rec, seen)
    seen.offset = start + whole


def _fold(rec: dict[str, Any], seen: _Seen) -> None:
    content = (rec.get("message") or {}).get("content")
    if rec.get("type") == "user":
        text = typed(rec)
        if text and not text.startswith(BOARD) and not FEEDBACK.match(text):
            seen.plan = None  # new words of his: the old plan is over
        return
    if rec.get("type") != "assistant" or not isinstance(content, list):
        return
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text":
            for n, total, text in STEP.findall(str(block.get("text") or "")):
                if 1 <= int(n) <= int(total):
                    seen.plan = (int(n), int(total), _clip(text))
        elif block.get("type") == "tool_use":
            data = block.get("input")
            seen.action = label(str(block.get("name") or ""), data if isinstance(data, dict) else {}) or seen.action


def _clip(text: str) -> str:
    line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "").strip("*_`").strip()
    return line if len(line) <= TEXT else f"{line[: TEXT - 1].rstrip()}…"


def label(name: str, data: dict[str, Any]) -> str:
    """Return a tool call in a few words, "" for one that is no work by itself."""

    def arg(*keys: str) -> str:
        return next((v.strip() for k in keys if isinstance(v := data.get(k), str) and v.strip()), "")

    if name in QUIET:
        return ""
    if name in FILES and (path := arg("file_path", "notebook_path")):
        return _clip(f"{FILES[name]} {Path(path).name}")
    if name == "WebFetch" and (host := urlsplit(arg("url")).hostname):
        return _clip(f"Reading {host}")
    if name in {"Grep", "Glob", "WebSearch"} and (what := arg("pattern", "query")):
        return _clip(f"Searching {'the web ' if name == 'WebSearch' else ''}for {what}")
    return _clip(arg("description") or CD.sub("", arg("command"))) or _clip(name.removeprefix("mcp__").replace("_", " "))
