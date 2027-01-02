"""The one size cap of a todo note: 15 KB of UTF-8, the same rule as every other file (kuhy, 2026-12-04, T2647).

kuhy: "all notes should take no longer than 15KB". A note kuhy writes (the board's + dialog, a part edit) is
refused over it; the notes the board writes itself keep under it by emptying closed sections and capping a
ticket's text (`compact.py`). Pure: no other todoimpl import, so every layer may use it.
"""

from __future__ import annotations

from typing import Final

MAX_BYTES: Final = 15 * 1024


def size(*texts: str | None) -> int:
    """Return the UTF-8 size of the texts together (a note's title and body)."""
    return sum(len((text or "").encode()) for text in texts)


def fits(*texts: str | None) -> bool:
    """Say whether the texts together stay within the cap."""
    return size(*texts) <= MAX_BYTES


def fits_note(title: str, body: str) -> bool:
    """Say whether a note fits as the todo app counts it: `# <title>`, an empty line and the body."""
    return fits(f"# {title}\n\n{body}")


TOO_BIG: Final = f"note is over {MAX_BYTES // 1024} KB: shorten it"
