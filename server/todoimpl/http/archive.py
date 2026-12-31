"""GET /api/notes and POST /api/notes/set: the app's Notes page, every note of the todo store (82fa6b6d-0).

Contract: contracts/notes.schema.json. The answer's notes come packed (`z`: base64 of deflated JSON, what
`relay/packs.py` writes), because a relay answer is measured before it is packed.
"""

from __future__ import annotations

import base64
import json
import re
import zlib
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable
from urllib.parse import parse_qs

from .bodies import parse
from .reply import Reply, error_reply, json_reply

if TYPE_CHECKING:
    from .backend import Backend

GET_PATH = "/api/notes"
SET_PATH = "/api/notes/set"
NOTE_ID = re.compile(r"[0-9a-f]{8}")
STAMP = re.compile(r"[0-9TZa-f:.-]{0,100}")  # an HLC of the note store: `<ISO time>Z-<counter>-<node>`
STATUSES = ("todo", "in progress", "done", "abandoned")
PRIORITIES = ("low", "medium", "high")
WRONG = "body must be {id, status} or {id, priority}"


@runtime_checkable
class ArchiveApi(Protocol):
    """What the routes need from the service; its refusals are BackendError."""

    def changed(self, since: str) -> dict[str, Any]:
        """Return {stamp, notes, gone, left}: the notes changed after `since`."""
        ...

    def change(self, id8: str, *, status: str | None, priority: str | None) -> dict[str, Any]:
        """Set one of the two; return the note's {id, status, priority, evidence}."""
        ...


def _api(backend: Backend) -> ArchiveApi | None:
    api = getattr(backend, "note_archive", None)
    return api if isinstance(api, ArchiveApi) else None


def listing(backend: Backend, query: str) -> Reply:
    """Answer one page of notes changed after `?since=`."""
    if (api := _api(backend)) is None:
        return error_reply("not_found", "no such route")
    since = parse_qs(query).get("since", [""])[0]
    if STAMP.fullmatch(since) is None:
        return error_reply("bad_request", "since must be a stamp of an earlier answer")
    found = api.changed(since)
    held = {"notes": found["notes"], "gone": found["gone"]}
    raw = json.dumps(held, ensure_ascii=False, separators=(",", ":")).encode()
    z = base64.b64encode(zlib.compress(raw, 6)).decode()
    return json_reply({"stamp": found["stamp"], "left": found["left"], "z": z})


def handle(backend: Backend, raw: bytes) -> Reply:
    """Set one note's status or priority."""
    if (api := _api(backend)) is None:
        return error_reply("not_found", "no such route")
    body: dict[str, Any] | str = parse(raw)
    if isinstance(body, str):
        return error_reply("bad_request", body)
    status, priority = body.get("status"), body.get("priority")
    known = status in STATUSES if "status" in body else priority in PRIORITIES
    if set(body) not in ({"id", "status"}, {"id", "priority"}) or not known:
        return error_reply("bad_request", WRONG)
    if not isinstance(body["id"], str) or NOTE_ID.fullmatch(body["id"]) is None:
        return error_reply("bad_request", "id must be a note's first 8 characters")
    return json_reply({"ok": True, "note": api.change(body["id"], status=status, priority=priority)})
