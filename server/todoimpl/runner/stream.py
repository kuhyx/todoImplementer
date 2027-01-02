"""The status line that ends a turn (`D: ...`, `Q: ...`): where it is in a text, and its letter."""

from __future__ import annotations

import re

# Same accepted forms as ~/.claude/hooks/status_tag_stop.py (long forms still pass there).
TAG_LINE = re.compile(
    r"^[\s>*_#-]*(?:(CONTINUING) in new session"
    r"|(DONE|RUNNING|QUESTION|NEEDS ACTION)[*_]*\s*|([DRQAC])[*_]*):",
    re.MULTILINE,
)
LONG = {"DONE": "D", "RUNNING": "R", "QUESTION": "Q", "NEEDS ACTION": "A", "CONTINUING": "C"}


def last_tag_match(text: str) -> re.Match[str] | None:
    """Return the match of the last status-tag line in `text`, None without one."""
    found = None
    for match in TAG_LINE.finditer(text):
        found = match
    return found


def tag_letter(match: re.Match[str]) -> str:
    """Return the status letter (D/R/Q/A/C) a TAG_LINE match stands for."""
    return match.group(3) or LONG[match.group(1) or match.group(2)]


def last_tag_line(text: str) -> tuple[str, str] | None:
    """Return (letter, text after the colon) of the last status-tag line, None without one."""
    found = last_tag_match(text)
    if found is None:
        return None
    line_end = text.find("\n", found.end())
    rest = text[found.end() : None if line_end < 0 else line_end]
    return tag_letter(found), rest.strip(" \t*_`")
