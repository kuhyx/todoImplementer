"""The transcript's long poll: `?after=<end>&wait=1` answers once a whole new line is written (kuhy, 2026-12-15: "just watch it")."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from todoimpl.http import sessions


def _transcript(tmp_path: Path) -> tuple[Path, int]:
    path = tmp_path / "s.jsonl"
    path.write_bytes(b'{"a":1}\n')
    return path, path.stat().st_size


def test_it_answers_as_soon_as_a_whole_line_is_written(tmp_path: Path) -> None:
    path, end = _transcript(tmp_path)

    def write() -> None:
        time.sleep(0.2)
        with path.open("ab") as out:
            out.write(b'{"b":2}\n')

    threading.Thread(target=write).start()
    began = time.monotonic()
    assert sessions.grown(path, end, limit=5, step=0.02)
    assert time.monotonic() - began < 2


def test_a_line_still_being_written_does_not_end_the_wait(tmp_path: Path) -> None:
    path, end = _transcript(tmp_path)
    with path.open("ab") as out:
        out.write(b'{"b":')
    assert not sessions.grown(path, end, limit=0.2, step=0.02)


def test_no_new_line_waits_out_the_limit(tmp_path: Path) -> None:
    path, end = _transcript(tmp_path)
    began = time.monotonic()
    assert not sessions.grown(path, end, limit=0.2, step=0.02)
    assert time.monotonic() - began >= 0.2


def test_a_line_written_before_the_ask_answers_at_once(tmp_path: Path) -> None:
    path, end = _transcript(tmp_path)
    with path.open("ab") as out:
        out.write(b'{"b":2}\n')
    began = time.monotonic()
    assert sessions.grown(path, end, limit=5, step=0.02)
    assert time.monotonic() - began < 0.5


def test_a_missing_transcript_answers_at_once(tmp_path: Path) -> None:
    assert not sessions.grown(tmp_path / "gone.jsonl", 0, limit=5, step=0.02)
