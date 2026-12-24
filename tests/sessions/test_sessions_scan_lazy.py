"""The board's lazy scan: new, changed and deleted transcripts show at once, old ones within a walk."""

from __future__ import annotations

import os
import time
from typing import TYPE_CHECKING

from todoimpl.sessions import scan as scan_mod

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _keys(
    scanner: scan_mod.Scanner, projects: Path, *, lazy: bool = True, hot: tuple[str, ...] = ()
) -> dict[str, tuple[int, int]]:
    scanner.scan(projects, lazy=lazy, hot=hot)
    return {os.path.basename(p): key for f in scanner._folders.values() for p, key in f.files.items()}


def test_a_lazy_scan_sees_new_written_and_deleted_transcripts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "-home-x"
    folder.mkdir()
    (folder / "a.jsonl").write_text("1\n")
    old = folder / "old.jsonl"
    old.write_text("1\n")
    past = time.time() - scan_mod.RECENT - 60
    os.utime(old, (past, past))
    scanner = scan_mod.Scanner()
    assert set(_keys(scanner, tmp_path)) == {"a.jsonl", "old.jsonl"}
    (folder / "a.jsonl").write_text("1\n22\n")
    (folder / "sub").mkdir()
    (tmp_path / "-home-y").mkdir()
    (tmp_path / "-home-y" / "b.jsonl").write_text("333\n")
    found = _keys(scanner, tmp_path)
    assert (found["a.jsonl"][1], found["b.jsonl"][1]) == (5, 4)
    with old.open("a") as out:  # written in place, long after its last write
        out.write("4444\n")
    assert _keys(scanner, tmp_path)["old.jsonl"][1] == 2
    monkeypatch.setattr(scan_mod, "FULL_EVERY", 0.0)
    assert _keys(scanner, tmp_path)["old.jsonl"][1] == 7
    (folder / "a.jsonl").unlink()
    assert set(_keys(scanner, tmp_path, lazy=False)) == {"b.jsonl", "old.jsonl"}


def test_an_old_transcript_of_a_running_session_is_seen_at_once(tmp_path: Path) -> None:
    folder = tmp_path / "-home-x"
    folder.mkdir()
    old = folder / "old.jsonl"
    old.write_text("1\n")
    past = time.time() - scan_mod.RECENT - 60
    os.utime(old, (past, past))
    scanner = scan_mod.Scanner()
    _keys(scanner, tmp_path)
    old.write_text("1\n4444\n")
    os.utime(old, (past + 1, past + 1))
    assert _keys(scanner, tmp_path)["old.jsonl"][1] == 2
    assert _keys(scanner, tmp_path, hot=("old", "gone"))["old.jsonl"][1] == 7


def test_only_a_folder_that_changed_is_gone_through_again(tmp_path: Path) -> None:
    projects = tmp_path / "projects"  # the suite keeps a folder of its own beside it
    projects.mkdir()
    for name in ("-home-x", "-home-y"):
        (projects / name).mkdir()
        (projects / name / f"{name[-1]}.jsonl").write_text("1\n")
    scanner = scan_mod.Scanner()
    asked: list[int] = []
    real = scanner._sessions
    scanner._sessions = lambda files, keep: asked.append(len(files)) or real(files, keep)  # type: ignore[method-assign]
    scanner.scan(projects, lazy=True)
    scanner.scan(projects, lazy=True)
    scanner.scan(projects)
    assert asked == [1, 1]
    (projects / "-home-y" / "z.jsonl").write_text("1\n")
    assert scanner.scan(projects, lazy=True)[1] == 3
    assert asked == [1, 1, 2]
