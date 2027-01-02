"""The temp dir sweeper removes dead `flutter_tools.*` dirs within minutes (kuhy, 2026-12-07).

The 63 GB /var/disktmp filled up: board runs left about 10 GB of dead flutter dirs an hour, and the old rule
kept each one 6 h. A dir now goes once nothing in it was written for GRACE s and no process names it.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from todoimpl.runner import disktmp

NOW = 1_000_000.0


def _dir(root: Path, name: str, age: float) -> Path:
    path = root / name
    (path / "compiler").mkdir(parents=True)
    (path / "compiler" / "output.dill").write_text("x", encoding="utf-8")
    for one in (path / "compiler" / "output.dill", path / "compiler", path):
        os.utime(one, (NOW - age, NOW - age))
    return path


def _proc(tmp_path: Path, *cmdlines: str) -> Path:
    proc = tmp_path / "proc"
    for pid, cmd in enumerate(cmdlines, start=100):
        one = proc / str(pid)
        (one / "fd").mkdir(parents=True)
        (one / "cmdline").write_bytes(cmd.replace(" ", "\0").encode())
        (one / "cwd").symlink_to(tmp_path)
        (one / "maps").write_text("", encoding="utf-8")
    (proc / "self").mkdir(parents=True)  # not a pid: skipped
    return proc


def test_a_dead_dir_goes_after_the_grace_and_a_used_one_stays(tmp_path: Path) -> None:
    root = tmp_path / "disk"
    dead = _dir(root, "flutter_tools.DEAD", disktmp.GRACE + 60)
    used = _dir(root, "flutter_tools.USED", disktmp.GRACE + 60)
    young = _dir(root, "flutter_tools.YOUNG", disktmp.GRACE - 60)
    proc = _proc(tmp_path, f"frontend_server --output-dill {used}/compiler/output.dill")
    assert disktmp.sweep(root, NOW, proc) == 1
    assert not dead.exists()
    assert used.exists()
    assert young.exists()


def test_a_fresh_file_deep_inside_keeps_the_dir(tmp_path: Path) -> None:
    root = tmp_path / "disk"
    busy = _dir(root, "flutter_tools.BUSY", disktmp.GRACE + 60)
    os.utime(busy / "compiler" / "output.dill", (NOW - 10, NOW - 10))  # the run still writes
    assert disktmp.sweep(root, NOW, _proc(tmp_path)) == 0
    assert busy.exists()


def test_a_dir_untouched_past_stale_goes_even_while_named(tmp_path: Path) -> None:
    root = tmp_path / "disk"
    hung = _dir(root, "flutter_tools.HUNG", disktmp.STALE + 60)
    assert disktmp.sweep(root, NOW, _proc(tmp_path, f"flutter_tester {hung}/x.dill")) == 1
    assert not hung.exists()


def test_open_files_and_the_cwd_count_as_use(tmp_path: Path) -> None:
    root = tmp_path / "disk"
    by_fd = _dir(root, "flutter_tools.FD", disktmp.GRACE + 60)
    by_cwd = _dir(root, "flutter_tools.CWD", disktmp.GRACE + 60)
    proc = _proc(tmp_path, "dart", "dart")
    (proc / "100" / "fd" / "3").symlink_to(by_fd / "compiler" / "output.dill")
    (proc / "101" / "cwd").unlink()
    (proc / "101" / "cwd").symlink_to(by_cwd)
    assert disktmp.in_use(root, proc) == {"flutter_tools.FD", "flutter_tools.CWD"}
    assert disktmp.sweep(root, NOW, proc) == 0


def test_other_dirs_and_a_name_that_only_starts_alike_are_left(tmp_path: Path) -> None:
    root = tmp_path / "disk"
    mine = _dir(root, "workout_app_test_X", disktmp.STALE + 60)
    dead = _dir(root, "flutter_tools.AB", disktmp.GRACE + 60)
    proc = _proc(tmp_path, f"flutter_tester {root}/flutter_tools.ABC/x.dill")  # another dir's name
    assert disktmp.sweep(root, NOW, proc) == 1
    assert mine.exists()
    assert not dead.exists()


def test_d2c43923_a_killed_runs_ram_dir_goes_at_once_and_a_live_ones_stays(tmp_path: Path) -> None:
    root = tmp_path / "shm"
    dead = _dir(root, "todoimpl-test.7.AAAAAA", 1)
    live = _dir(root, "todoimpl-test.100.BBBBBB", 1)
    orphan = _dir(root, "todoimpl-test.8.CCCCCC", 1)  # its wrapper was killed, its compiler runs on
    other = _dir(root, "somebody-else", 1)
    proc = _proc(tmp_path, "flutter", f"frontend_server --output-dill {orphan}/flutter_tools.X/output.dill")
    assert disktmp.sweep_ram(root, proc) == 1
    assert not dead.exists()
    assert live.exists()
    assert orphan.exists()
    assert other.exists()


def test_the_way_back_sweeps_at_its_start_and_ends_at_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(disktmp.VAR, str(tmp_path))
    dead = _dir(tmp_path, "flutter_tools.DEAD", disktmp.STALE)  # NOW is long ago: stale by the real clock
    sweeper = disktmp.Sweeper(ram=tmp_path / "shm")
    sweeper.start()
    deadline = time.monotonic() + 10
    while dead.exists():
        assert time.monotonic() < deadline
        time.sleep(0.02)
    sweeper.stop()
