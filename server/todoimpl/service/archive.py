"""Every note of the todo store, the closed ones too: what the app's Notes page shows (82fa6b6d-0).

The todo app is gone from the phone and the PC; its notes stay in the todo MCP's store, and this page is where
kuhy finds, reads, reopens and closes them. Reads come straight from the store's file (one listing over the MCP
would be 1,200 requests); every write goes through the MCP, the file is never written here.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from todoimpl.http.backend import BackendError
from todoimpl.todo_mcp.model import TodoError, is_absent, upstream_text

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from todoimpl.todo_mcp.client import TodoClient

STORE: Final = Path(".local") / "share" / "todo-mcp" / "todo_notes.json"
STATUSES: Final = ("todo", "in progress", "done", "abandoned")  # the store's numbers, in order
PRIORITIES: Final = ("low", "medium", "high")
PAGE: Final = 1_500_000  # characters of notes in one answer; a relay answer holds 4 MB at most
EVIDENCE: Final = "done manually: kuhy closed it on the Notes page"


def store_path(env: Mapping[str, str] | None = None) -> Path:
    """Return the file the todo MCP keeps its notes in."""
    env = os.environ if env is None else env
    return Path(env.get("TODOIMPL_NOTE_STORE") or Path(env.get("HOME") or Path.home()) / STORE)


def _pick(names: tuple[str, ...], value: object) -> str:
    return names[value] if isinstance(value, int) and 0 <= value < len(names) else names[0]


def _row(note: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    """Return the note's newest stamp and what the page needs of it, None for a deleted note."""
    fields = note.get("fields", {})
    stamp = max([str(pair[1]) for pair in fields.values()] + [str(note.get("deleted_hlc") or "")])
    if note.get("deleted"):
        return stamp, None
    held = {name: pair[0] for name, pair in fields.items()}
    row = {
        "id": note["id"][:8],
        "text": held.get("text") or "",
        "status": _pick(STATUSES, held.get("status")),
        "priority": _pick(PRIORITIES, held.get("priority")),
        "repo": held.get("repo") or "",
        "created": held.get("created_at") or "",
        "updated": held.get("updated_at") or held.get("created_at") or "",
        "by": held.get("created_by") or "kuhy",  # old notes lack it: his
        "evidence": held.get("evidence") or "",
    }
    return stamp, row


class NoteArchive:
    """Reads the store's file (again only when it changed) and writes through the todo MCP."""

    def __init__(self, client: TodoClient, path: Path, *, wrote: Callable[[], object], page: int = PAGE) -> None:
        """`wrote` runs after each change, so the board shows it at once."""
        self._client, self._path, self._wrote, self._page = client, path, wrote, page
        self._lock = threading.Lock()
        self._seen: tuple[int, int] | None = None
        self._rows: list[tuple[str, str, dict[str, Any] | None]] = []  # (stamp, id8, row), oldest change first

    def _read(self) -> list[tuple[str, str, dict[str, Any] | None]]:
        with self._lock:
            try:
                stat = self._path.stat()
                seen = (stat.st_mtime_ns, stat.st_size)
                if seen != self._seen:
                    held = json.loads(self._path.read_bytes())
                    rows = [(*_row(note), note["id"][:8]) for note in held.values()]
                    self._rows = sorted(((s, i, r) for s, r, i in rows), key=lambda found: found[:2])
                    self._seen = seen
            except (OSError, ValueError) as exc:
                msg = f"the note store does not read: {type(exc).__name__}"
                raise BackendError("upstream_unavailable", msg) from exc
            return self._rows

    def changed(self, since: str) -> dict[str, Any]:
        """Return the notes changed after stamp `since` ("" = all), oldest change first, one page of them.

        `gone`: ids deleted since. `left`: how many changes are still to come; ask again with `stamp` then.
        Changes of one stamp are never cut apart, or the next page would miss the rest of them.
        """
        rows = [found for found in self._read() if found[0] > since]
        notes: list[dict[str, Any]] = []
        gone: list[str] = []
        size, took, stamp = 0, 0, since
        for at, id8, row in rows:
            if size >= self._page and at != stamp:
                break
            stamp, took = at, took + 1
            if row is None:
                gone.append(id8)
                continue
            size += len(row["text"])
            notes.append(row)
        return {"stamp": stamp, "notes": notes, "gone": gone, "left": len(rows) - took}

    def change(self, id8: str, *, status: str | None, priority: str | None) -> dict[str, Any]:
        """Set a note's status or priority; return both as they are now.

        A note of a card on the board follows the todo app's own rule: done rests the card, open brings it back.
        """
        try:
            if status == "done":
                self._client.close_task(id8, EVIDENCE)
                status = None
            if status is not None or priority is not None:
                now = self._client.update_task(id8, status=status, priority=priority)
            else:
                now = self._client.get_task(id8)
        except TodoError as exc:
            code = "not_found" if is_absent(exc) else "upstream_unavailable"
            raise BackendError(code, upstream_text(str(exc))) from exc
        finally:
            self._wrote()
        return {"id": id8, "status": now.status, "priority": now.priority, "evidence": now.evidence or ""}
