"""A build goes before the board's other work on the disk, and the board may use the PC's free CPUs (d2c43923)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock

SLICE = Path(__file__).parents[2] / "deploy" / "todoimpl.slice"


@pytest.mark.skipif(
    "/gatecap.slice/" in Path("/proc/self/cgroup").read_text(), reason="a capped git hook skips the queue"
)
@pytest.mark.skipif(shutil.which("ionice") is None, reason="no ionice here")
def test_a_build_is_not_in_the_idle_disk_class(tmp_path: Path) -> None:
    shims = buildlock.ensure(buildlock.root())
    fakebin, log = tmp_path / "fakebin", tmp_path / "log"
    fakebin.mkdir()
    executable(fakebin / "cargo", f'#!/bin/bash\nionice -p $$ > "{log}"\n')
    env = {k: v for k, v in os.environ.items() if k != buildlock.HELD_VAR}
    env |= {"PATH": f"{shims}:{fakebin}:{os.environ['PATH']}", buildlock.CARD_VAR: "c"}
    subprocess.run(["cargo", "build"], env=env, check=True, capture_output=True, timeout=30)
    assert log.read_text().strip() == "best-effort: prio 0"


def test_the_board_yields_by_weight_and_leaves_two_threads_free() -> None:
    values = dict(re.findall(r"^(\w+)=(.+)$", SLICE.read_text(), re.MULTILINE))
    assert values["CPUQuota"] == "2200%"  # of 24 threads; 1600 % stopped builds next to free threads
    assert int(values["CPUWeight"]) < 100  # the desktop's app.slice has 100  # noqa: PLR2004
