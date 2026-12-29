"""The newest file a session made for kuhy: the one it sent, or named in its reply (DOCS-term.md, "Open file").

A session ended with "Open ~/Downloads/navy-ships-3d.html in your browser", and he opened it by typing
(7fedabfb-2, 2026-12-29). Only a file that a viewer opens counts: `xdg-open` could run a script or a `.desktop` file.
"""

from __future__ import annotations

import json
import mmap
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import opener

if TYPE_CHECKING:
    from collections.abc import Iterator

TAIL = 4 << 20  # bytes read back from the transcript's end
SENT = b'"SendUserFile"'
SAID = b'"type":"text"'
VIEWED = frozenset(
    ".html .htm .pdf .png .jpg .jpeg .gif .webp .avif .svg .mp4 .webm .mkv .mov .mp3 .wav .ogg .flac .m4a"
    " .csv .xlsx .xls .ods .docx .doc .odt .pptx .odp .epub .zip .apk .stl .glb".split()
)
NOTES = frozenset({".md", ".txt"})  # opened when sent; a reply also names those it only read
QUOTED = re.compile(r"[`(<\"]((?:~|/)[^`)>\"\n]+)")  # may hold spaces
BARE = re.compile(r"(?<![\w/.:~])((?:~/|/)[^\s`'\"<>()*,;]+)")
GONE = "the file is gone"

# What a transcript's tail names, by its path, for as long as the file is the same (mtime_ns, size).
_READ: dict[str, tuple[tuple[int, int], tuple[tuple[str, bool], ...]]] = {}
READ_MAX = 512


def _lines(path: Path, size: int) -> Iterator[bytes]:
    """Yield the lines that may send or name a file, last line first."""
    with path.open("rb") as handle, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        end, floor = len(mm), max(0, size - TAIL)
        while end > floor:
            start = mm.rfind(b"\n", 0, end) + 1
            line = mm[start:end]
            if b'"type":"assistant"' in line and (SENT in line or SAID in line):
                yield line
            end = start - 1


def _named(rec: dict[str, Any]) -> list[tuple[str, bool]]:
    """Return the (path, sent) pairs of one assistant record, in the order it gives them."""
    message = rec.get("message")
    content = message.get("content") if isinstance(message, dict) and not rec.get("isSidechain") else None
    out: list[tuple[str, bool]] = []
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "tool_use" and block.get("name") == "SendUserFile":
            files = (block.get("input") or {}).get("files")
            out += [(f, True) for f in files if isinstance(f, str)] if isinstance(files, list) else []
        elif block.get("type") == "text":
            text = str(block.get("text") or "")
            hits = sorted((m.start(1), m.group(1)) for rx in (QUOTED, BARE) for m in rx.finditer(text))
            out += [(hit.strip().rstrip(".:!?"), False) for _, hit in hits]
    return out


def _paths(transcript: Path) -> tuple[tuple[str, bool], ...]:
    """Return every path the tail sends or names with a viewed suffix, newest record first."""
    st = transcript.stat()
    sig, key = (st.st_mtime_ns, st.st_size), str(transcript)
    if (hit := _READ.get(key)) is not None and hit[0] == sig:
        return hit[1]
    out: dict[tuple[str, bool], None] = {}
    for line in _lines(transcript, st.st_size) if st.st_size else ():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        for path, sent in _named(rec) if isinstance(rec, dict) else ():
            if Path(path).suffix.lower() in (VIEWED | NOTES if sent else VIEWED):
                out[path, sent] = None
    if len(_READ) >= READ_MAX:
        _READ.clear()
    _READ[key] = (sig, tuple(out))
    return _READ[key][1]


def _real(path: str, *, sent: bool, skip: Path | None) -> str | None:
    """Return the file's real path when Open may show it, else None."""
    home = Path.home()
    try:
        full = (home / path[2:] if path.startswith("~/") else Path(path)).resolve(strict=True)
        if not full.is_file() or full.suffix.lower() not in VIEWED | NOTES:
            return None
    except OSError, ValueError:
        return None
    if skip is not None and full.is_relative_to(skip.resolve()):
        return None  # the card's own source tree
    if full.is_relative_to(home):
        hidden = any(part.startswith(".") for part in full.relative_to(home).parts)
        return str(full) if sent or not hidden else None
    return str(full) if full.is_relative_to("/tmp") else None  # noqa: S108 - where sessions draw their pictures


def newest(transcript: str | None, skip: Path | None = None) -> str | None:
    """Return the newest file the session sent or named that is still there, None without one."""
    if not transcript:
        return None
    try:
        found = _paths(Path(transcript))
    except OSError, ValueError:
        return None
    return next((real for path, sent in found if (real := _real(path, sent=sent, skip=skip))), None)


def reason(path: str) -> str | None:
    """Return why Open cannot show the file now, None when it can."""
    if not Path(path).is_file():
        return GONE
    return None if opener.display() is not None else opener.NO_DISPLAY


def show(path: str, *, folder: bool = False) -> None:
    """Open the file, or its folder, on kuhy's screen. Raises RuntimeError with the reason it cannot."""
    if (why := reason(path)) is not None:
        raise RuntimeError(why)
    opener.open_path(str(Path(path).parent) if folder else path)
