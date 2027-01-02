import os
import stat
from pathlib import Path

import pytest
from todoimpl.board import state as store
from todoimpl.board.state import RunState


def test_t1211_state_save_fsyncs_the_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    kinds: list[bool] = []
    real = os.fsync

    def spy(fd: int) -> None:
        kinds.append(stat.S_ISDIR(os.fstat(fd).st_mode))
        real(fd)

    monkeypatch.setattr(os, "fsync", spy)
    store.save(tmp_path, RunState(task_id="abcd1234-0", stage="plan"))
    assert kinds == [False, True]
