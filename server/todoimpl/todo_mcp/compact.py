"""Keep the board's own notes under kuhy's 15 KB cap without moving a section (T2647, `notesize.py`).

A section never moves: an umbrella child's run id is its place (`<note>-<index + 1>`) and a repo part's key is
`<note>-<section index>`, so dropping a closed section would hand an open child a closed one's run dir. What
goes is the text nobody reads again: a closed child keeps its heading, box and first line (its title on the
Done card); a `## [x]` section keeps its heading and a short `closed:` line. A ticket's text is capped when it
is filed (`trim_ticket`).
"""

from __future__ import annotations

import re
from typing import Final

from todoimpl.umbrella import note

from .items import _headed

CLOSED_KEEP: Final = 160  # characters of a closed section's `closed:` line or a closed child's first line
TICKET_BYTES: Final = 1200  # a ticket's text on a one-note: 12 of them fill a note
LINE_CHARS: Final = 300  # one line of a ticket (an `Error:` or `Detail:` line can be thousands)
_KEEP: Final = re.compile(r"^[ \t]*(?:Error-Signature|Reset-Key|done|done_check):", re.IGNORECASE)


def keep_line(line: str) -> bool:
    """Say whether a ticket line is an identity line every copy keeps (signature, reset key, done check)."""
    return _KEEP.match(line) is not None


def _cut(line: str, size: int) -> str:
    return line if len(line) <= size else line[: size - 1].rstrip() + "…"


def compact(body: str) -> str:
    """Return the body with closed sections and closed umbrella children emptied in place."""
    lines = body.split("\n")
    found = _headed(body)  # every `## ` heading outside fences, with its line number
    keep_first = note.is_umbrella(body)
    if keep_first:
        kids = note.children(body)
        if len(kids) != len(found):  # a heading that is no child: positions unsure, leave the note as it is
            return body
        closed = {kid.index for kid in kids if kid.done}
    else:
        closed = {n for n, part in enumerate(found) if part.done}
    if not closed:
        return body
    out: list[str] = []
    at = 0
    for n, part in enumerate(found):
        out += lines[at : part.heading + 1]
        at = part.heading + 1 + len(part.lines)
        if n not in closed:
            out += part.lines
            continue
        text = [line for line in part.lines if line.strip()]
        if keep_first:  # a closed child: its title line, and its signatures so a twin is still known
            kept = text[:1] + [line for line in text[1:] if line.strip().startswith("Error-Signature:")]
        else:  # a `## [x]` section: its closed: line
            kept = [line for line in text if line.startswith("closed:")][:1]
        out += [_cut(line, CLOSED_KEEP) for line in kept]
    out += lines[at:]
    return "\n".join(out)


def trim_ticket(text: str, budget: int = TICKET_BYTES) -> str:
    """Return a ticket's text within `budget` bytes: lines cut, the tail dropped, its identity lines kept."""
    if len(text.encode()) <= budget:
        return text
    lines = text.split("\n")
    must = [line for line in lines if _KEEP.match(line)]
    room = budget - sum(len(line.encode()) + 1 for line in must)
    kept: list[str] = []
    for line in lines:
        if _KEEP.match(line):
            continue
        cut = _cut(line, LINE_CHARS)
        size = len(cut.encode()) + 1
        if size > room:
            kept.append("…")
            break
        kept.append(cut)
        room -= size
    return "\n".join([*kept, *must]).strip()
