"""A call under capped.sh waits on the shared limits, not on its own small cap (2026-12-24).

Such a call saw 2 GB of room, needed 3 GB, stood first in line for minutes and kept two slots empty.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from todoimpl.runner import buildqueue, flutter_parts

ROOM_SH = Path(buildqueue.__file__).with_name("buildlock_room.sh")
MB = 1024 * 1024


def _limit(where: Path, max_mb: int) -> None:
    where.mkdir(parents=True, exist_ok=True)
    (where / "memory.max").write_text(f"{max_mb * MB}\n")
    (where / "memory.current").write_text("0\n")
    (where / "memory.stat").write_text("inactive_file 0\n")


def test_a_capped_call_is_held_back_by_shared_limits_only(tmp_path: Path) -> None:
    fs = tmp_path / "fs"
    _limit(fs / "capped.slice", 500)
    _limit(fs / "capped.slice/capped-ab.slice", 40)
    _limit(fs / "capped.slice/capped-ab.slice/capped-1.scope", 20)
    (tmp_path / "cgroup").write_text("0::/capped.slice/capped-ab.slice/capped-1.scope\n")
    env = {k: v for k, v in os.environ.items() if k != flutter_parts.ROOM_VAR}
    env |= {"TODOIMPL_BUILD_CGROUP_ROOT": str(fs), "TODOIMPL_BUILD_CGROUP_FILE": str(tmp_path / "cgroup")}
    done = subprocess.run(
        ["bash", "-c", f'source "{ROOM_SH}"; room; echo "$ROOM"'], env=env, capture_output=True, text=True, check=True
    )
    assert done.stdout == "500\n"
