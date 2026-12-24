"""How long a held build would have taken with the PC to itself (kuhy, 2026-12-24).

A build over 60 s is its repo's problem only when it would still take over 60 s without the other builds: at
load 45 the same APK took 101 s that takes 39 s on a quiet PC. The kernel counts, per thread, the time it ran and
the time it stood ready but got no CPU (`/proc/<pid>/task/<tid>/schedstat`); the second one includes the time a CPU
quota held it back (measured on 7.3.9: both add up to the wall time under a quota). `Meter` adds that up every
`STEP` s over the build's whole process tree:

- a stretch of `wall` s in which its threads ran `cpu` s and waited `delay` s would have taken `alone` s;
- threads that wait for each other are no contention: `alone` is never under `cpu / width`, where `width` is
  the CPUs the build may use (its cgroups' quota, else all);
- a stretch nobody could measure (no such file, a server restart, too few of its threads seen) counts in full.

So missing data makes a build look slow, never contended: it is filed against its repo.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

STEP = 2.0  # s between two looks at a held build
GAP = 15.0  # a longer stretch between two looks says too little about what happened in it
SEEN = 0.25  # the threads we saw must hold this share of the tree's CPU time, else we cannot tell
PROC = Path("/proc")
CGROUP = Path("/sys/fs/cgroup")
NS = 1e9

Threads = dict[int, tuple[float, float]]  # thread id: s on a CPU, s ready but waiting for one


def alone(wall: float, cpu: float, delay: float, width: float) -> float:
    """Return how long a stretch of `wall` s would have taken had its threads never waited for other work."""
    if wall <= 0:
        return 0.0
    busy = cpu + delay
    saved = delay * min(1.0, wall / busy) if busy > 0 else 0.0
    return min(wall, max(wall - saved, cpu / max(width, 0.01)))


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:  # the process is gone, or the kernel has no such file
        return ""


def threads(pids: list[int]) -> Threads:
    """Return every live thread's time on a CPU and its wait for one."""
    found: Threads = {}
    for pid in pids:
        for task in (PROC / str(pid) / "task").glob("*"):
            words = _read(task / "schedstat").split()
            if len(words) >= 2:  # noqa: PLR2004 - run time, run delay, timeslices
                found[int(task.name)] = (int(words[0]) / NS, int(words[1]) / NS)
    return found


def _cgroups(pid: int) -> list[Path]:
    """Return a process's cgroup and the ones above it, nearest first."""
    line = next((x for x in _read(PROC / str(pid) / "cgroup").splitlines() if x.startswith("0::")), "")
    path = CGROUP / line[3:].strip("/") if line else CGROUP
    return [p for p in (path, *path.parents) if p != CGROUP and CGROUP in p.parents]


def width(pids: list[int]) -> float:
    """Return how many CPUs the processes may use at once: the smallest quota above any of them, else all."""
    cpus = float(os.cpu_count() or 1)
    for group in {g for pid in pids for g in _cgroups(pid)}:
        quota, _, period = _read(group / "cpu.max").partition(" ")
        if quota.isdigit() and period.strip().isdigit():
            cpus = min(cpus, int(quota) / int(period))
    return cpus


def periods(pid: int) -> tuple[int, int] | None:
    """Return (quota periods, throttled ones) of the nearest cgroup with a CPU quota; None when there is none."""
    for group in _cgroups(pid):
        stat = dict(line.split() for line in _read(group / "cpu.stat").splitlines() if len(line.split()) == 2)  # noqa: PLR2004
        if int(stat.get("nr_periods", 0)):
            return int(stat["nr_periods"]), int(stat.get("nr_throttled", 0))
    return None


@dataclass
class Meter:
    """What one held build used and waited for, from the moment it got its slot."""

    since: float  # when it got the slot
    last: float = 0.0  # when we last looked
    alone: float = 0.0  # s it would have taken so far without other work
    cpu: float = 0.0
    waited: float = 0.0  # s its threads stood ready without a CPU, all threads added up
    unknown: float = 0.0  # s of the hold nobody measured (counted in full)
    loads: list[float] = field(default_factory=list)
    quota: tuple[int, int] | None = None
    throttled: float | None = None  # share of the quota periods in which its CPU quota ran out
    seen: Threads = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Count from the moment it got the slot."""
        self.last = self.last or self.since

    @property
    def wall(self) -> float:
        """How long it held the slot up to the last look."""
        return max(0.0, self.last - self.since)

    @property
    def load(self) -> float | None:
        """The PC's average load over the hold."""
        return sum(self.loads) / len(self.loads) if self.loads else None

    def look(self, now: float, total: float, tasks: Threads, cpus: float) -> None:
        """Add the stretch since the last look: the tree's CPU seconds so far and its live threads."""
        span = now - self.last
        if span <= 0:
            return
        fresh = (0.0, 0.0)  # a thread we did not know began in this stretch
        ran = sum(max(0.0, c - self.seen.get(tid, fresh)[0]) for tid, (c, _) in tasks.items())
        stood = sum(max(0.0, d - self.seen.get(tid, fresh)[1]) for tid, (_, d) in tasks.items())
        used = max(ran, total - self.cpu)
        known = bool(tasks) and span <= GAP and ran >= SEEN * used
        self.alone += alone(span, used, stood, cpus) if known else span
        self.unknown += 0.0 if known else span
        self.cpu, self.waited = self.cpu + used, self.waited + stood
        self.last, self.seen = now, tasks

    def surroundings(self, load: float | None, quota: tuple[int, int] | None) -> None:
        """Add the PC's load and the CPU quota's counters at this look."""
        if load is not None:
            self.loads.append(load)
        if quota is None:
            return
        self.quota = self.quota or quota
        ran, held = quota[0] - self.quota[0], quota[1] - self.quota[1]
        self.throttled = held / ran if ran > 0 else self.throttled

    def text(self) -> str:
        """Return the numbers for a ticket: what it would take alone, CPU, wait, throttling, load."""
        parts = [f"about {self.alone:.0f} s without other work", f"{self.cpu:.0f} s CPU"]
        parts.append(f"{self.waited:.0f} s of its threads' time waiting for a CPU")
        if self.throttled is not None:
            parts.append(f"CPU limit hit in {self.throttled:.0%} of the time")
        if self.load is not None:
            parts.append(f"load {self.load:.0f}")
        if self.unknown >= 1:
            parts.append(f"{self.unknown:.0f} s not measured")
        return ", ".join(parts)
