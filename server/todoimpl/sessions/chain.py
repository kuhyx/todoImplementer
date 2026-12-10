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

    def title(self, session_id: str) -> str:
        """Return the title a row shows: the root session's own title for a continuation."""
        current, seen = session_id, {session_id}
        while (parent := self._parent.get(current)) is not None and parent in self._sessions:
            if parent in seen or len(seen) > MAX_DEPTH:
                break
            seen.add(parent)
            current = parent
        found = self._sessions.get(current)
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
