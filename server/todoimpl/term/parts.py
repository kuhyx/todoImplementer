"""Parts added to a repo card after its session started go into that session (DOCS-term.md, "New parts").

A repo card's first prompt holds its parts as they were then. A part that lands later (the board's +, a
session moved to the board, a ticket) would sit on the card unseen, and Done closes every part on the card.
So a Start on a card whose session exists sends the new parts into it, as kuhy types a new ask into a
session at work. `run.extra["term_parts"]` keeps the keys the session was given.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.errors import close as errors_close
from todoimpl.newtask import images
from todoimpl.repotask import files

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState
    from todoimpl.repotask.model import Part
    from todoimpl.todo_mcp.items import Item

SEEN = "term_parts"
MOVED = "moved_parts"  # old part key -> new one: the repo's notes were folded into one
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


def unseen(st: RunState, item: Item, run_dir: Path) -> list[Part]:
    """Return the parts the session was never given."""
    known = set(given(st, run_dir))
    return [p for p in work(item) if p.key not in known]


def text(parts: list[Part], run_dir: Path | None = None) -> str:
    """Return the message for the session: each part as the first prompt shows it.

    A ticket among them brings the command that closes it once done (`errors/close.py`).
    """
    blocks = [images.localize(f"### Part {p.key}: {p.title}\n{p.body}".rstrip(), images.root())[0] for p in parts]
    if run_dir is not None and errors_close.has_tickets([p.body for p in parts]):
        blocks.append(errors_close.hint(run_dir.name, run_dir.parent))
    return "\n\n".join([HEAD, *blocks])
