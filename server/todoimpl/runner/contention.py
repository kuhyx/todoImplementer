"""How long a held build would have taken with the PC to itself (kuhy, 2026-12-24).

A build over 60 s is its repo's problem only when it would still take over 60 s without the other builds: at
load 45 the same APK took 101 s that takes 39 s on a quiet PC. The kernel counts, per thread, the time it ran and
the time it stood ready but got no CPU (`/proc/<pid>/task/<tid>/schedstat`); the second one includes the time a CPU
quota held it back (measured on 7.3.9: both add up to the wall time under a quota). `Meter` adds that up every
`STEP` s over the build's whole process tree:

- a stretch of `wall` s in which its threads ran `cpu` s and waited `delay` s would have taken `alone` s;
- threads that wait for each other are no contention: `alone` is never under `cpu / width`, where `width` is
  the CPUs the build may use (its cgroups' quota, else all);
- a build's own threads queue for a CPU too, on a PC with nothing else to do: a cold APK build waited 21 s that way
  (2026-12-28). So other work has only its share of the wait: how much of the CPU time the build left over it used
  (`crowd.py`). On a full PC that is all. One build of 61 s beside 2.8 busy CPUs of 24 had counted as a full PC.
  And other work never costs a build more than the CPU time it took;
- the time it stood still because other work kept the disk busy or had the memory goes, too: on 24 Dec the PC read
  215 MB per second, and a lint of 5 s took 102 s with 13 s of CPU. The states of its threads show the wait for a
  disk (`still`). The kernel's own count of it (`io.pressure`) is no use here: it shares a thread's wait out over the
  CPUs the thread woke on, and showed 0.8 of 8.9 s. The wait for memory is that count (`memory.pressure`, `full`), so
  it is the least it can have been. A wait for a page that was pushed out of the memory is both: only the longer goes;
- what the build causes itself stays: a memory limit of its own that it hit, the time a CPU quota of its own scope
  (`capped.sh`: 2.4 CPUs) held it back, which the kernel counts too (`held_back`), the time its reads and writes take on a
  quiet disk (`QUIET_DISK`), and each wait for a disk while other work moves little on it (`OTHERS`);
- a stretch nobody could measure (no such file, a gap over `GAP` s, too few of its threads seen) counts in full.
  A server restart is such a gap only for as long as it takes: `heldsave.py` keeps the meter.

So missing data makes a build look slow, never contended: it is filed against its repo.
"""

from __future__ import annotations

import os
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

from .crowd import crowd

STEP = 2.0  # s between two looks at a held build
GAP = 15.0  # a longer stretch between two looks says too little about what happened in it
SEEN = 0.25  # the threads we saw must hold this share of the tree's CPU time, else we cannot tell
PROC = Path("/proc")
CGROUP = Path("/sys/fs/cgroup")
BLOCK = Path("/sys/block")
SECTOR = 512  # bytes, whatever the disk itself uses
NS = 1e9
# Bytes per s one thread reads from this PC's quiet disk in the slowest way there is: single pages of 4 KB in no order,
# one after the other (measured: 48 MB). So a build that moves much data keeps at least the time that takes.
QUIET_DISK = 50e6
OTHERS = 100e6  # bytes per s: other work that moves less does not keep the disk busy (24 Dec: 215 MB, quiet: 2-17 MB)
LOOKS = 4  # at the threads' states each time, `APART` s apart: a build that reads many files wakes for each
APART = 0.02

Threads = dict[int, tuple[float, float]]  # thread id: s on a CPU, s ready but waiting for one


class Waits(NamedTuple):
    """The counters of the cgroup a build runs in, and what the build itself read and wrote."""

    group: Path
    memory: float  # s in which none of its processes could run, as all that had work waited for memory
    hits: int  # times it hit a memory limit of its own (not one it shares with other work)
    still: float  # share of the looks just now in which none ran and one waited for a disk
    moved: float  # bytes the build's processes read from disks and wrote to them
    disks: float  # bytes all work on the PC read from its disks and wrote to them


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


def held_back(pids: list[int]) -> dict[Path, float]:
    """Return the s that each scope's own CPU quota held its threads back; a slice's quota is shared with other work.

    That count is the wait of the threads for a CPU: 27.9 of 27.9 s, 7.8 of 8.4 s and 2.9 of 3.0 s (2026-12-27).
    """
    scopes = {g for pid in pids for g in _cgroups(pid) if g.suffix == ".scope"}
    counts = {g: _count(_read(g / "cpu.stat"), "throttled_usec", " ") for g in scopes}
    return {g: count / 1e6 for g, count in counts.items() if count is not None}


def _count(text: str, line: str, mark: str) -> int | None:
    """Return the number after `mark` in the line that starts with `line`; None when there is none."""
    number = next((x.partition(mark)[2] for x in text.splitlines() if x.startswith(line)), "").strip()
    return int(number) if number.isdigit() else None


def still(pids: list[int]) -> float:
    """Return the share of a few quick looks in which no thread ran and at least one waited for a disk."""
    seen = 0
    for look in range(LOOKS):
        if look:
            time.sleep(APART)
        tasks = (task for pid in pids for task in (PROC / str(pid) / "task").glob("*"))
        states = {_read(task / "stat").rpartition(")")[2][1:2] for task in tasks}
        seen += "D" in states and "R" not in states
    return seen / LOOKS


def _disks() -> float:
    """Return the bytes read from and written to the PC's real disks since it started."""
    words = [_read(disk.parent / "stat").split() for disk in BLOCK.glob("*/device")]
    return sum(SECTOR * (int(w[2]) + int(w[6])) for w in words if len(w) > 6)  # noqa: PLR2004 - sectors read, written


def waits(pids: list[int]) -> Waits | None:
    """Return the counters of the cgroup most of the processes are in; None when nobody counts one of them."""
    groups = Counter(above[0] for pid in pids if (above := _cgroups(pid)))
    if not groups:
        return None
    group = groups.most_common(1)[0][0]
    memory = _count(_read(group / "memory.pressure"), "full ", "total=")
    hits = _count(_read(group / "memory.events.local"), "max ", " ")
    if memory is None or hits is None:
        return None
    files = [_read(PROC / str(pid) / "io") for pid in pids]
    moved = sum(_count(text, name, " ") or 0 for text in files for name in ("read_bytes:", "write_bytes:"))
    return Waits(group, memory / 1e6, hits, still(pids), moved, _disks())


@dataclass
class Meter:
    """What one held build used and waited for, from the moment it got its slot."""

    since: float  # when it got the slot
    last: float = 0.0  # when we last looked
    alone: float = 0.0  # s it would have taken so far without other work
    cpu: float = 0.0
    waited: float = 0.0  # s its threads stood ready without a CPU, all threads added up
    stalled: float = 0.0  # s it stood still because other work had the memory
    disk: float = 0.0  # s it stood still because other work kept the disk busy
    unknown: float = 0.0  # s of the hold nobody measured (counted in full)
    loads: list[float] = field(default_factory=list)
    quota: tuple[int, int] | None = None
    throttled: float | None = None  # share of the quota periods in which its CPU quota ran out
    seen: Threads = field(default_factory=dict)
    counters: Waits | None = None  # its cgroup's counters at the last look
    held: dict[Path, float] = field(default_factory=dict)  # `held_back` at the last look
    busy: dict[int, float] = field(default_factory=dict)  # `cores` at the last look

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

    def _still(self, new: Waits | None, span: float, idle: float) -> tuple[float, float]:
        """Return the s of this stretch it waited for memory and for a disk because of other work.

        `idle`: the s in which its busiest thread neither ran nor stood ready, the most it can have stood still.
        """
        last, self.counters = self.counters, new
        if last is None or new is None or new.group != last.group:
            return 0.0, 0.0  # nobody counted: the time counts as its own
        memory = min(idle, new.memory - last.memory) if new.hits == last.hits else 0.0
        moved = new.moved - last.moved  # less than before: a process ended and took its count along
        busy = moved >= 0 and new.disks - last.disks - moved >= OTHERS * span
        disk = min(idle, new.still * span) - moved / QUIET_DISK if busy else 0.0
        return max(0.0, memory), max(0.0, disk)

    def look(
        self, now: float, total: float, tasks: Threads, cpus: float, counters: Waits | None = None,
        held: dict[Path, float] | None = None, busy: dict[int, float] | None = None,
    ) -> None:  # fmt: skip
        """Add the stretch since the last look: the tree's CPU seconds, its live threads, its other waits."""
        span = now - self.last
        if span <= 0:
            return
        fresh = (0.0, 0.0)  # a thread we did not know began in this stretch
        each = [[max(0.0, a - b) for a, b in zip(t, self.seen.get(n, fresh), strict=True)] for n, t in tasks.items()]
        ran, stood = (sum(one[i] for one in each) for i in (0, 1))
        held = held or {}
        own = sum(max(0.0, s - self.held.get(scope, s)) for scope, s in held.items())  # its own quota, no other work
        used = max(ran, total - self.cpu)
        known = bool(tasks) and span <= GAP and ran >= SEEN * used
        memory, disk = self._still(counters, span, max(0.0, span - max(map(sum, each), default=0.0)))
        still = min(max(memory, disk), max(0.0, span - used / max(cpus, 0.01))) if known else 0.0
        share, least = crowd(self.busy, busy or {}, span, used)
        took = alone(span - still, used, max(0.0, stood - own) * share, cpus)
        self.alone += max(took, (span - still) * least) if known else span
        if disk > memory:
            self.disk += still
        else:
            self.stalled += still
        self.unknown += 0.0 if known else span
        self.cpu, self.waited = self.cpu + used, self.waited + stood
        self.last, self.seen, self.held, self.busy = now, tasks, held, busy or {}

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
        if self.stalled >= 1:
            parts.append(f"{self.stalled:.0f} s without memory, as other work had it")
        if self.disk >= 1:
            parts.append(f"{self.disk:.0f} s waiting for a disk that other work kept busy")
        if self.throttled is not None:
            parts.append(f"CPU limit hit in {self.throttled:.0%} of the time")
        if self.load is not None:
            parts.append(f"load {self.load:.0f}")
        if self.unknown >= 1:
            parts.append(f"{self.unknown:.0f} s not measured")
        return ", ".join(parts)
