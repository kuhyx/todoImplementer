"""A session's job that only waits is stopped early (T2681; DOCS-peer.md, "Jobs").

d3142f69-0 (2026-12-07): the session ran its build chain outside the job, the chain died at its first
stage, and the job `until grep -q ALLDONE ps_chain.out; do sleep 5; done` polled for a marker nothing would
ever write. The 1 h limit (T2667) was the only end. A job whose processes are all waiters (a shell, sleep,
grep, tail ...) and whose output has not grown for `jobs.IDLE_LIMIT` seconds is stopped; the session resumes
with the reason and the process names, and checks what it waited for. A build, a test run, adb or a `flock`
on the build lock is work.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

SAMPLE = 5.0  # seconds between two looks
# `comm` names (15 characters at most) of processes that only wait or poll.
WAITERS = frozenset({
    "bash", "sh", "dash", "zsh", "sleep", "grep", "egrep", "fgrep", "pgrep", "pidof", "tail", "head", "cat",
    "test", "[", "timeout", "true", "false", "ls", "stat", "wc", "date", "inotifywait", "watch",
})  # fmt: skip
PROC = Path("/proc")
CGROUP = Path("/sys/fs/cgroup")
UNIT_PREFIX = "todoimpl-job-"
REASON = (
    "the job only waited ({names}) and wrote no output for {idle:g} s, so what it waits for has most likely "
    "ended or failed: check it, and run the work itself in the job, not a wait for it"
)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _unit_pids() -> list[int] | None:
    """Return the pids of this host's own job unit (its cgroup), None outside one (direct mode, tests)."""
    line = next((x for x in _read(PROC / "self" / "cgroup").splitlines() if x.startswith("0::")), "")
    group = line[3:].strip()
    if not group.rsplit("/", 1)[-1].startswith(UNIT_PREFIX):
        return None
    text = _read(CGROUP / group.lstrip("/") / "cgroup.procs")
    return [int(x) for x in text.split() if x.isdigit()] or None


def _descendants(root: int) -> list[int]:
    """Return `root` and every process below it, by the parent pid in /proc/<pid>/stat."""
    children: dict[int, list[int]] = {}
    for entry in PROC.iterdir():
        if not entry.name.isdigit():
            continue
        stat = _read(entry / "stat")
        fields = stat[stat.rfind(")") + 2 :].split()  # comm may hold spaces and parens
        if len(fields) > 1 and fields[1].isdigit():
            children.setdefault(int(fields[1]), []).append(int(entry.name))
    found, todo = [], [root]
    while todo:
        pid = todo.pop()
        found.append(pid)
        todo.extend(children.get(pid, []))
    return found


def names(root: int) -> list[str]:
    """Return the `comm` of every live process of the job but its host, sorted, one per name."""
    pids = _unit_pids() or _descendants(root)
    own = os.getpid()
    return sorted({n for pid in pids if pid != own and (n := _read(PROC / str(pid) / "comm").strip())})


class Idle:
    """Says when a job has only waited, and written nothing, for `limit` seconds."""

    def __init__(
        self, out: Path, root: int, limit: float, now: Callable[[], float] = time.monotonic
    ) -> None:  # fmt: skip
        """Watch the job whose output is `out` and whose command runs as `root`."""
        self.out, self.root, self.limit, self.now = out, root, limit, now
        self.size = -1
        self.since = now()
        self.seen: list[str] = []

    def check(self) -> bool:
        """Take one look; True once the job has been idle past the limit."""
        try:
            size = self.out.stat().st_size
        except OSError:
            size = -1
        now = self.now()
        if size != self.size:
            self.size, self.since, self.seen = size, now, []
            return False
        current = names(self.root)
        if any(n not in WAITERS for n in current):
            self.since, self.seen = now, []
            return False
        self.seen = sorted(set(self.seen) | set(current))
        return now - self.since > self.limit

    def reason(self) -> str:
        """Return the exit record's error: what the job ran and how long it was idle."""
        return REASON.format(names=", ".join(self.seen) or "no process", idle=self.limit)
