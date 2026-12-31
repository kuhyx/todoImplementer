"""The app's Notes page: every note of the store, page by page, and a change through the todo MCP."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from todoimpl.http.backend import BackendError
from todoimpl.service.archive import EVIDENCE, NoteArchive
from todoimpl.todo_mcp.model import Task, TodoError

NODE = "Z-0000-0ab1"


def note(n: int, text: str, day: int, *, deleted: bool = False, **fields: Any) -> dict[str, Any]:
    at = f"2026-12-{day:02d}T10:00:00.000{NODE}"
    held = {"text": text, "priority": 1, "status": 0, "created_at": "2026-12-01T09:00:00", **fields}
    found = {"id": f"{n:08x}-0000", "fields": {k: [v, at] for k, v in held.items()}, "deleted": deleted}
    return found | {"deleted_hlc": at if deleted else None}


class Client:
    """Records what is written; answers as the todo MCP would."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.failure: TodoError | None = None

    def close_task(self, id8: str, evidence: str) -> None:
        self.calls.append(("close", id8, evidence))

    def update_task(self, id8: str, **fields: str | None) -> Task:
        self.calls.append(("update", id8, fields))
        return self.get_task(id8)

    def get_task(self, id8: str) -> Task:
        if self.failure:
            raise self.failure
        return Task(id8, "t", "", None, "todo", "high", None)


@pytest.fixture
def made(tmp_path: Path) -> Callable[..., NoteArchive]:
    def make(*notes: dict[str, Any], page: int = 1000) -> NoteArchive:
        path = tmp_path / "notes.json"
        path.write_text(json.dumps({n["id"]: n for n in notes}), encoding="utf-8")
        pokes: list[int] = []
        archive = NoteArchive(Client(), path, wrote=lambda: pokes.append(1), page=page)  # type: ignore[arg-type]
        archive.pokes = pokes  # type: ignore[attr-defined]
        return archive

    return make


def test_a_page_holds_what_changed_after_the_stamp(made: Callable[..., NoteArchive]) -> None:
    archive = made(
        note(1, "Old\n\nbody", 1, status=2, evidence="pushed", repo="kuhyx/a", created_by="claude"),
        note(2, "New", 3, priority=2, status=3),
        note(3, "Removed", 2, deleted=True),
    )
    whole = archive.changed("")
    assert [n["id"] for n in whole["notes"]] == ["00000001", "00000002"]
    assert whole["gone"] == ["00000003"] and whole["left"] == 0
    old, new = whole["notes"]
    assert (old["status"], old["repo"], old["by"], old["evidence"]) == ("done", "kuhyx/a", "claude", "pushed")
    assert (new["status"], new["priority"], new["repo"], new["by"]) == ("abandoned", "high", "", "kuhy")
    assert archive.changed(whole["stamp"]) == {"stamp": whole["stamp"], "notes": [], "gone": [], "left": 0}
    later = archive.changed(f"2026-12-01T10:00:00.000{NODE}")
    assert [n["id"] for n in later["notes"]] == ["00000002"] and later["gone"] == ["00000003"]


def test_a_long_archive_comes_in_pages_and_one_stamp_is_never_cut(made: Callable[..., NoteArchive]) -> None:
    archive = made(*(note(n, "x" * 60, day) for n, day in enumerate((1, 1, 1, 2, 3))), page=100)
    first = archive.changed("")
    assert (len(first["notes"]), first["left"]) == (3, 2)  # the three of day 1 stay together
    second = archive.changed(first["stamp"])
    assert (len(second["notes"]), second["left"]) == (2, 0)


def test_the_file_is_read_again_when_it_changed(made: Callable[..., NoteArchive]) -> None:
    archive = made(note(1, "a", 1))
    assert len(archive.changed("")["notes"]) == 1
    made(note(1, "a", 1), note(2, "b", 2))  # the same file, written by the todo MCP
    assert len(archive.changed("")["notes"]) == 2


def test_no_store_says_so(tmp_path: Path) -> None:
    with pytest.raises(BackendError) as told:
        NoteArchive(Client(), tmp_path / "none.json", wrote=lambda: None).changed("")  # type: ignore[arg-type]
    assert told.value.code == "upstream_unavailable"


def test_a_change_goes_through_the_todo_mcp(made: Callable[..., NoteArchive]) -> None:
    archive = made(note(1, "a", 1))
    client: Any = archive._client  # noqa: SLF001 - the recorder
    archive.change("00000001", status="done", priority=None)
    archive.change("00000001", status="abandoned", priority=None)
    now = archive.change("00000001", status=None, priority="high")
    assert client.calls == [
        ("close", "00000001", EVIDENCE),
        ("update", "00000001", {"status": "abandoned", "priority": None}),
        ("update", "00000001", {"status": None, "priority": "high"}),
    ]
    assert now == {"id": "00000001", "status": "todo", "priority": "high", "evidence": ""}
    assert len(archive.pokes) == 3  # type: ignore[attr-defined]
    client.failure = TodoError("no live note with id 00000001")
    with pytest.raises(BackendError) as told:
        archive.change("00000001", status="todo", priority=None)
    assert told.value.code == "not_found"
