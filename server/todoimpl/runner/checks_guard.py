"""One check run per run dir: a new run first stops the run a previous server left behind (T1889).

Checks are the server's own children, each in its own process group so a timeout can kill the whole tree.
The board unit stops with KillMode=process, so a restart leaves a running check alive while the new server
runs the checks again in the same worktree; two `make test` runs there delete each other's coverage files
(`cov-clean`, `coverage combine`) and the survivor reports 49 % coverage. Nobody reads the old run's result
any more, so the new run stops it. `<run dir>/checks.pgid` holds the group id and its leader's start time;
the start time keeps a reused pid from being killed.
"""

from __future__ import annotations

import contextlib
from pathlib import Path

RECORD = "checks.pgid"


def proc_stat(pid: int) -> tuple[str, str] | None:
    """Return (state, start time in clock ticks) of the process, or None when it is gone."""
    try:
        stat = (Path("/proc") / str(pid) / "stat").read_text(encoding="utf-8")
    except OSError:
        return None
    fields = stat.rsplit(")", 1)[1].split()  # comm may hold spaces; fields from 3 on follow the last ')'
    return fields[0], fields[19]  # state is field 3, starttime field 22


def remember(run_dir: Path, pid: int) -> None:
    """Record the group a check just started; a pid that is already gone needs no record."""
    if (stat := proc_stat(pid)) is not None:
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / RECORD).write_text(f"{pid} {stat[1]}\n", encoding="utf-8")


def forget(run_dir: Path, pid: int) -> None:
    """Drop the record once the check is over, unless a newer run already replaced it."""
    record = run_dir / RECORD
    with contextlib.suppress(OSError):
        if record.read_text(encoding="utf-8").split()[:1] == [str(pid)]:
            record.unlink()
