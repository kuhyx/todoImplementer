"""`peek`: the board's read-only state load, parsed once per version of the file (board/state.py)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.board import state as store

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_peek_parses_an_unchanged_state_once_and_sees_every_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = tmp_path / "abcd1234-0"
    store.save(run, store.RunState(task_id=run.name, stage="plan"))
    reads: list[object] = []
    real = store.load
    monkeypatch.setattr(store, "load", lambda d: reads.append(d) or real(d))
    first, second = store.peek(run), store.peek(run)
    assert first == second == real(run)
    assert len(reads) == 1
    assert first is not None
    first.stage = "failed"  # the caller's own copy
    assert store.peek(run) == second
    store.save(run, store.RunState(task_id=run.name, stage="gate"))
    found = store.peek(run)
    assert found is not None
    assert found.stage == "gate"
    (run / store.FILE).unlink()
    assert store.peek(run) is None
