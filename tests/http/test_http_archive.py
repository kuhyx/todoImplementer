"""GET /api/notes and POST /api/notes/set: the strict query and body, the contract answers."""

import base64
import json
import zlib
from typing import Any

import pytest
from contract_lib import validate
from httpfakes import Live, call

NOTE = {
    "id": "aaaa1111", "text": "Title\n\nbody", "status": "done", "priority": "medium", "repo": "kuhyx/a",
    "created": "2026-12-01T09:00:00", "updated": "2026-12-02T09:00:00", "by": "kuhy", "evidence": "pushed",
}  # fmt: skip
STAMP = "2026-12-02T09:00:00.000Z-0000-0ab1"


class Archive:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def changed(self, since: str) -> dict[str, Any]:
        self.calls.append(("changed", since))
        return {"stamp": STAMP, "notes": [NOTE], "gone": ["bbbb2222"], "left": 3}

    def change(self, id8: str, *, status: str | None, priority: str | None) -> dict[str, Any]:
        self.calls.append(("change", id8, status, priority))
        return {"id": id8, "status": status or "todo", "priority": priority or "low", "evidence": ""}


@pytest.fixture
def archive(live: Live) -> Archive:
    found = Archive()
    live.backend.note_archive = found  # type: ignore[attr-defined]
    return found


def test_the_page_comes_packed(live: Live, archive: Archive) -> None:
    r = call(live.port, "GET", "/api/notes?since=2026-12-01T00%3A00%3A00.000Z")
    page = r.json()
    validate("notes", page)
    held = json.loads(zlib.decompress(base64.b64decode(page["z"])))
    validate("notes", held, "held")
    assert held == {"notes": [NOTE], "gone": ["bbbb2222"]}
    assert (r.status, page["stamp"], page["left"]) == (200, STAMP, 3)
    assert archive.calls == [("changed", "2026-12-01T00:00:00.000Z")]
    assert call(live.port, "GET", "/api/notes").status == 200  # no stamp: from the start
    assert call(live.port, "GET", "/api/notes?since=yesterday").status == 400


@pytest.mark.parametrize("change", [{"status": "todo"}, {"priority": "high"}])
def test_one_change(live: Live, archive: Archive, change: dict[str, str]) -> None:
    body = {"id": "aaaa1111", **change}
    validate("notes", body, "set_body")
    r = call(live.port, "POST", "/api/notes/set", body, live.post_headers())
    assert r.status == 200, r.body
    validate("notes", r.json()["note"], "state")
    assert archive.calls == [("change", "aaaa1111", change.get("status"), change.get("priority"))]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"id": "aaaa1111"},
        {"id": "aaaa1111", "status": "gone"},
        {"id": "aaaa1111", "status": None},
        {"id": "aaaa1111", "status": "todo", "priority": "low"},
        {"id": "../etc", "status": "todo"},
        {"id": 7, "status": "todo"},
    ],
)
def test_a_wrong_body_changes_nothing(live: Live, archive: Archive, body: Any) -> None:
    assert call(live.port, "POST", "/api/notes/set", body, live.post_headers()).status == 400
    assert archive.calls == []


def test_a_change_needs_the_token(live: Live, archive: Archive) -> None:
    body = {"id": "aaaa1111", "status": "todo"}
    assert call(live.port, "POST", "/api/notes/set", body, {}).status == 403
    assert archive.calls == []


def test_a_backend_without_an_archive_has_no_such_route(live: Live) -> None:
    assert call(live.port, "GET", "/api/notes").status == 404
