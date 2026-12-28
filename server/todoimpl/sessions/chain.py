"""`cont-auto-<id>` chains: the title a continuation shows and the links both ways (kuhy, 2026-12-08).

The context gate names the session it starts for `<id>` `cont-auto-<id>`. That name is the gate's, not
kuhy's, so the row shows the title of the session it continues, followed back to the first one; `name` keeps
the raw name for the details line. `continues` points back one step, `continued_by` forward to the newest
session that went on from this one.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from pathlib import Path

    from .parse import Session

CONT: Final = re.compile(r"^cont-auto-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$")
MAX_DEPTH: Final = 50  # a chain longer than this (or a loop) stops there


class Chains:
    """The continuation links among one scan's sessions."""

    def __init__(self, sessions: dict[str, Session]) -> None:
        """Index every `cont-auto-<id>` name both ways (the newest continuation wins)."""
        self._sessions = sessions
        self._parent: dict[str, str] = {}
        newest: dict[str, Session] = {}
        for session in sessions.values():
            if found := CONT.match(session.title):
                parent = found.group(1)
                self._parent[session.id] = parent
                if parent not in newest or newest[parent].mtime_ns < session.mtime_ns:
                    newest[parent] = session
        self._child = {parent: child.id for parent, child in newest.items()}

    def root(self, session_id: str) -> Session | None:
        """Return the first session of the chain that is still there, the session itself when it continues none."""
        current, seen = session_id, {session_id}
        while (parent := self._parent.get(current)) is not None and parent in self._sessions:
            if parent in seen or len(seen) > MAX_DEPTH:
                break
            seen.add(parent)
            current = parent
        return self._sessions.get(current)

    def title(self, session_id: str) -> str:
        """Return the title a row shows: the root session's own title for a continuation."""
        found = self.root(session_id)
        return found.title if found is not None else ""

    def continues(self, session_id: str) -> dict[str, str] | None:
        """Return the session this one continues ({id, title}), None when it is no continuation."""
        parent = self._parent.get(session_id)
        if parent is None:
            return None
        return {
            "id": parent,
            "title": self.title(parent) if parent in self._sessions else self.title(session_id),
        }

    def continued_by(self, session_id: str) -> dict[str, str] | None:
        """Return the newest session that went on from this one ({id, title}), else None."""
        child = self._child.get(session_id)
        return None if child is None else {"id": child, "title": self.title(child)}


def previous(session_id: str, projects: Path) -> str | None:
    """Return the id of the session `session_id` continues (its title is `cont-auto-<id>`), else None.

    Reads that one transcript, not the whole scan: a card's session is not in the sessions scan. The card's drawer
    shows the earlier session above, so what kuhy sent just before a handoff stays in view on a fresh open
    (kuhy, 2026-12-15, 1a0b134a-0: "I send the message to this task and it did not appear").
    """
    from .parse import read_session  # noqa: PLC0415 - parse is heavy and only this lookup needs it here

    path = next(iter(sorted(projects.glob(f"*/{session_id}.jsonl"))), None)
    try:
        session = read_session(path, headless=True) if path is not None else None
    except OSError:
        return None
    found = CONT.match(session.title) if session is not None else None
    return found.group(1) if found is not None else None
