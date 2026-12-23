"""The board's lazy scan: new, changed and deleted transcripts show at once, old ones within a walk."""

from __future__ import annotations

import os
import time
from typing import TYPE_CHECKING

from todoimpl.sessions import scan as scan_mod

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _keys(scanner: scan_mod.Scanner, projects: Path, *, lazy: bool = True) -> dict[str, tuple[int, int]]:
    with scanner._lock:
        return {os.path.basename(p): key for p, key in scanner._transcripts(projects, lazy=lazy)}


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
    monkeypatch.setattr(scan_mod, "WALK_EVERY", 0.0)
    assert _keys(scanner, tmp_path)["old.jsonl"][1] == 7
    (folder / "a.jsonl").unlink()
    assert set(_keys(scanner, tmp_path, lazy=False)) == {"b.jsonl", "old.jsonl"}
