"""A git hook limited by kuhyx/utils gate_cap.sh does not wait for the build lock (072e36aa)."""

from __future__ import annotations

import fcntl
import os
import subprocess
from typing import TYPE_CHECKING

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock

if TYPE_CHECKING:
    from pathlib import Path

SCOPE = ["systemd-run", "--user", "--scope", "--quiet", "--collect"]


def _user_systemd() -> bool:
    try:
        return subprocess.run([*SCOPE, "true"], capture_output=True, timeout=10, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.mark.skipif(not _user_systemd(), reason="needs a systemd user session")
@pytest.mark.parametrize(("unit_slice", "runs"), [("gatecap.slice", True), ("other.slice", False)])
def test_only_a_capped_git_hook_skips_a_busy_build_lock(tmp_path: Path, unit_slice: str, runs: bool) -> None:
    executable(tmp_path / "cargo", "#!/bin/bash\necho built\n")
    base = buildlock.root()
    buildlock.ensure(base)
    (base / buildlock.HOLDER).write_text("card-x (godot --import) since 12:00")
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        buildlock.CARD_VAR: "card-g",
        "TODOIMPL_BUILD_SLOTS": "1",
        "TODOIMPL_BUILD_CAP": "2",
    }
    argv = [*SCOPE, f"--slice={unit_slice}", str(base / buildlock.WRAPPER), "cargo", "build"]
    with (base / buildlock.LOCK).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        done = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=20, check=False)
    assert ("built" in done.stdout) is runs, done.stderr
    assert ("waiting for build lock" in done.stderr) is not runs
