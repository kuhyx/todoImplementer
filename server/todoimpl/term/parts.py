"""Parts added to a repo card after its session started go into that session (DOCS-term.md, "New parts").

A repo card's first prompt holds its parts as they were then. A part that lands later (the board's +, a
session moved to the board, a ticket) would sit on the card unseen, and Done closes every part on the card.
So a Start on a card whose session exists sends the new parts into it, as kuhy types a new ask into a
session at work. `run.extra["term_parts"]` keeps the keys the session was given.
"""

from __future__ import annotations

import hashlib
import re
from typing import TYPE_CHECKING

from todoimpl.errors import close as errors_close
from todoimpl.newtask import images
from todoimpl.repotask import files

if TYPE_CHECKING:
    from collections.abc import Collection
    from pathlib import Path

    from todoimpl.board.state import RunState
    from todoimpl.repotask.model import Part
    from todoimpl.todo_mcp.items import Item

SEEN = "term_parts"
MOVED = "moved_parts"  # old part key -> new one: the repo's notes were folded into one
TEXTS = "term_texts"  # part key -> digest of the text the session was given: a key is a place in the note
_COUNTED = re.compile(r"(?m)^Seen:.*$|\[[ xX]\]")  # what a ticket's count and a tick change is no new ask
HEAD = "New work was added to this card's note. Do it as well:"


def work(item: Item) -> list[Part]:
    """Return the parts the session works on: not kuhy's own, not held by an older run."""
    return [p for p in item.parts if p.actionable]


def given(st: RunState, run_dir: Path) -> list[str]:
    """Return the keys of the parts the session was given.

    A card started before this record existed falls back to the parts of its last drive (`parts.json`).
    """
    seen = st.extra.get(SEEN)
    return [str(k) for k in seen] if isinstance(seen, list) else sorted(files.known(run_dir))


def mark(st: RunState, run_dir: Path, keys: list[str]) -> None:
    """Record that the session was given these parts too."""
    st.extra[SEEN] = list(dict.fromkeys([*given(st, run_dir), *keys]))


def rekey(st: RunState, run_dir: Path, moved: dict[str, str]) -> None:
    """Record the new keys of parts that moved to another note (`repotask/automerge.py`).

    A part the session has under its old key is not new work; the old key stays known, since the session was
    told that one (`errors/close.py` takes it).
    """
    seen = given(st, run_dir)
    mark(st, run_dir, [new for old, new in moved.items() if old in seen])
    before = st.extra.get(MOVED) or {}
    st.extra[MOVED] = {**{old: moved.get(new, new) for old, new in before.items()}, **moved}
    if texts := st.extra.get(TEXTS):
        st.extra[TEXTS] = {moved.get(key, key): was for key, was in texts.items()}


def digest(part: Part) -> str:
    """Return a short name of what the part asks, wherever it stands in the note."""
    asked = " ".join(_COUNTED.sub("", f"{part.title}\n{part.body}").split())
    return hashlib.sha256(asked.encode()).hexdigest()[:16]


def give(st: RunState, run_dir: Path, item: Item, left: Collection[str] = ()) -> None:
    """Record that the session has the parts the card holds now, but those `left` out, by key and by text."""
    has = [p for p in work(item) if p.key not in left]
    mark(st, run_dir, [p.key for p in has])
    st.extra[SEEN] = [key for key in st.extra[SEEN] if key not in left]  # its key may be a given one's old place
    st.extra[TEXTS] = {p.key: digest(p) for p in has}


def unseen(st: RunState, item: Item, run_dir: Path) -> list[Part]:
    """Return the parts the session was never given.

    A section put above others takes the key of the one it pushed down, and one written after a deleted section
    takes a key given before. A given text that stands under another key shows that; then the texts say which
    part is new.
    """
    known, texts = set(given(st, run_dir)), st.extra.get(TEXTS) or {}
    now = {p.key: digest(p) for p in work(item)}
    if any(was in texts.values() and texts.get(key) != was for key, was in now.items()):
        return [p for p in work(item) if now[p.key] not in texts.values()]
    return [p for p in work(item) if p.key not in known]


def text(parts: list[Part], run_dir: Path | None = None) -> str:
    """Return the message for the session: each part as the first prompt shows it.

    A ticket among them brings the command that closes it once done (`errors/close.py`).
    """
    blocks = [images.localize(f"### Part {p.key}: {p.title}\n{p.body}".rstrip(), images.root())[0] for p in parts]
    if run_dir is not None and errors_close.has_tickets([p.body for p in parts]):
        blocks.append(errors_close.hint(run_dir.name, run_dir.parent))
    return "\n\n".join([HEAD, *blocks])
