"""The scan cache survives a restart: the first Sessions request after a deploy parses nothing (2026-12-07).

A restart emptied the cache and the next /api/sessions parsed all 9000 transcripts: 21 s under load.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
import sessfix as fx
from todoimpl.sessions import parse, scan, scanstore

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def projects(sysroot: Path) -> Path:
    """Return the transcripts root under the disposable test tree."""
    return fx.projects_dir(sysroot)


def _counting(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    parsed: list[str] = []
    real = parse.read_session

    def read(path: Path) -> parse.Session | None:
        parsed.append(path.name)
        return real(path)

    monkeypatch.setattr(parse, "read_session", read)
    return parsed


def test_a_restarted_scanner_reads_the_file_and_parses_nothing(
    projects: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = tmp_path / "scan.json"
    fx.write(projects, fx.session("DONE: 3 passed"))
    first, _ = scan.Scanner(store=lambda: store).scan(projects)
    assert store.is_file()
    parsed = _counting(monkeypatch)
    again, scanned = scan.Scanner(store=lambda: store).scan(projects)  # a new process
    assert parsed == []
    assert scanned == 1
    assert again == first


def test_a_transcript_written_while_down_is_parsed_again(
    projects: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = tmp_path / "scan.json"
    fx.write(projects, fx.session("RUNNING: CI"))
    scan.Scanner(store=lambda: store).scan(projects)
    fx.write(projects, fx.session("DONE: green, and a longer answer"))
    parsed = _counting(monkeypatch)
    found, _ = scan.Scanner(store=lambda: store).scan(projects)
    assert parsed == [f"{fx.SID}.jsonl"]
    assert found[fx.SID].status == "done"


@pytest.mark.parametrize("text", ["", "{torn", '{"fields": ["old"], "rows": [["a", 1, 2, null]]}', "[]"])
def test_a_bad_or_old_file_starts_empty(tmp_path: Path, text: str) -> None:
    store = tmp_path / "scan.json"
    store.write_text(text, encoding="utf-8")
    assert scanstore.load(store) == {}
    assert scanstore.load(tmp_path / "missing.json") == {}


def test_a_bad_row_is_skipped_and_the_rest_kept(tmp_path: Path) -> None:
    store = tmp_path / "scan.json"
    scanstore.save(store, {"/a.jsonl": ((5, 6), None)})
    good = store.read_text(encoding="utf-8")
    store.write_text(good.replace('"rows":[', '"rows":[["bad"],'), encoding="utf-8")
    assert scanstore.load(store) == {"/a.jsonl": ((5, 6), None)}


def test_saves_are_spaced_out(projects: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = tmp_path / "scan.json"
    saves: list[int] = []
    monkeypatch.setattr(scanstore, "save", lambda _path, cache: saves.append(len(cache)))
    scanner = scan.Scanner(store=lambda: store)
    fx.write(projects, fx.session("DONE: one"))
    scanner.scan(projects)
    fx.write(projects, fx.session("DONE: two, a longer answer"))
    scanner.scan(projects)  # changed, but within SAVE_EVERY of the first save
    assert saves == [1]
