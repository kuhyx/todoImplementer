"""Builds that run at once each keep to a part of the processor with its own cache (d2c43923).

The PC's 24 threads are two halves of 6 cores, each half with its own L3 cache. Two APK builds at once took 50 to
54 s each when Linux spread them over both halves, and 45.6 s with one half each; one alone takes 43.5 s, also on
half of the threads (measured 2026-12-27, cold builds). They hardly waited for a CPU: they shared cores and caches,
so weights and quotas changed nothing. A build uses 3 threads on average, the widest one 7. A C++ build that fills
all 24 is none of these: it runs with no other build (`buildroom.whole`) and keeps all threads beside an emulator.

`Halves.look()` runs with each look of the hold ceiling. With two or more pieces of work (held builds, and the
board's Android emulators, which draw in software with up to 10 threads) each piece gets the half with the least
work and stays there; one piece alone may use all threads. Only the affinity of the processes changes, so a stopped
server or a PC with one cache leaves the rest to Linux. A thread that chose its own CPUs keeps them.
"""

from __future__ import annotations

import os
import time
from collections.abc import Hashable, Mapping
from dataclasses import dataclass
from pathlib import Path

PROC = Path("/proc")
CPUS = Path("/sys/devices/system/cpu")
SLICE = "/todoimpl.slice/"
EMULATOR = "qemu-system"
NEED = 3.0  # CPUs a build counts for at least: a young one has not shown its use yet
MOVE = 3.0  # CPUs by which a move must even the halves out: the caches start empty on the other half
SCAN = 10.0  # s between two searches for emulators
FADE = 0.3  # weight of the newest look in a piece's use
TICK = os.sysconf("SC_CLK_TCK")
CPU_FIELDS = slice(11, 13)  # utime stime, after the `)` that closes the command name

Cpus = frozenset[int]


@dataclass
class Piece:
    """A held build or an emulator: its processes, the CPU time they used, and where it runs."""

    pids: frozenset[int]
    cpu: float  # s used up to the last look
    at: float
    least: float = 0.0
    use: float = 0.0  # CPUs, smoothed
    half: int | None = None  # None: all threads

    @property
    def size(self) -> float:
        """The CPUs it counts for."""
        return max(self.use, self.least)

    def look(self, pids: frozenset[int], cpu: float, now: float) -> None:
        """Take over its processes and CPU time of now."""
        if now > self.at:
            self.use += FADE * (max(0.0, cpu - self.cpu) / (now - self.at) - self.use)
        self.pids, self.cpu, self.at = pids, cpu, now


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:  # the process is gone, or the PC has no such file
        return ""


def cpu_list(text: str) -> Cpus:
    """Return the CPUs of a kernel list like `0-5,12-17`."""
    found: set[int] = set()
    for part in text.strip().split(","):
        first, _, last = part.partition("-")
        if first.isdigit():
            found.update(range(int(first), int(last or first) + 1))
    return frozenset(found)


def groups() -> list[Cpus]:
    """Return the groups of CPUs that share an L3 cache, the one with the lowest CPU first."""
    shared = {cpu_list(_read(p)) for p in CPUS.glob("cpu[0-9]*/cache/index3/shared_cpu_list")}
    return sorted((s for s in shared if s), key=min)


def place(pieces: list[Piece], count: int) -> None:
    """Give each piece its half: it keeps the one it has, unless one move evens the halves out."""
    if len(pieces) < 2:  # noqa: PLR2004 - nothing to keep apart
        for piece in pieces:
            piece.half = None
        return
    load = [sum(p.size for p in pieces if p.half == i) for i in range(count)]
    for piece in sorted((p for p in pieces if p.half is None), key=lambda p: -p.size):
        piece.half = load.index(min(load))
        load[piece.half] += piece.size
    full, free = load.index(max(load)), load.index(min(load))
    gap = load[full] - load[free]
    after = {abs(gap - 2 * p.size): p for p in pieces if p.half == full and p.size > 0}
    if after and min(after) + MOVE <= gap:
        after[min(after)].half = free


def pin(pids: frozenset[int], cpus: Cpus, ours: set[Cpus]) -> None:
    """Let every thread of the processes run on `cpus` only; one whose CPUs we did not choose stays as it is."""
    for pid in pids:
        for task in (PROC / str(pid) / "task").glob("*"):
            try:
                now = frozenset(os.sched_getaffinity(int(task.name)))
                if now != cpus and now in ours:
                    os.sched_setaffinity(int(task.name), cpus)
            except OSError:  # the thread is gone, or a cgroup took these CPUs away
                continue


def emulators() -> list[int]:
    """Return the emulators the board started; kuhy's own run outside its slice."""
    return [
        int(proc.name)
        for proc in PROC.glob("[0-9]*")
        if _read(proc / "comm").startswith(EMULATOR) and SLICE in _read(proc / "cgroup")
    ]


def _used(pid: int) -> float:
    """Return the CPU seconds a process used."""
    fields = _read(PROC / str(pid) / "stat").rpartition(")")[2].split()
    return sum(int(f) for f in fields[CPU_FIELDS]) / TICK


class Halves:
    """Keeps the pieces of work apart; `look()` runs once per look at the held builds."""

    def __init__(self) -> None:
        """Read the processor's caches; with one cache there is nothing to do."""
        self.groups = groups()
        self.all: Cpus = frozenset().union(*self.groups)
        self._pieces: dict[Hashable, Piece] = {}
        self._emulators: list[int] = []
        self._scan = 0.0

    def look(self, builds: Mapping[Hashable, tuple[frozenset[int], float]], now: float | None = None) -> None:
        """Place every held build (its pids and CPU seconds) and every emulator, and pin their threads."""
        if len(self.groups) < 2:  # noqa: PLR2004 - one cache for all
            return
        now = time.monotonic() if now is None else now
        if now >= self._scan:
            self._scan, self._emulators = now + SCAN, emulators()
        seen = {key: (pids, cpu, NEED) for key, (pids, cpu) in builds.items()}
        seen |= {f"emulator {p}": (frozenset({p}), _used(p), 0.0) for p in self._emulators if (PROC / str(p)).exists()}
        ours = {self.all, *self.groups}
        for key in [key for key in self._pieces if key not in seen]:
            pin(self._pieces.pop(key).pids, self.all, ours)  # what lives on after the build is no part of it
        for key, (pids, cpu, least) in seen.items():
            piece = self._pieces.setdefault(key, Piece(pids, cpu, now, least))
            piece.look(pids, cpu, now)
        place(list(self._pieces.values()), len(self.groups))
        for piece in self._pieces.values():
            pin(piece.pids, self.all if piece.half is None else self.groups[piece.half], ours)
