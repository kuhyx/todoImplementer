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

A slice of the kernel's idle class (`background`: the AUR packages pacman-yay-gui compiles) takes only the CPU time
nothing else wants, but its threads still share cores with a build: beside a compile on 5 to 9 CPUs (one of level
weight) an APK build of 43 to 50 s took 60 to 62 s, and only 12 s of that were waits for a CPU. So while a build
is held, that work keeps to the half with the least building on it, and one build alone to the other. With no
build it gets every CPU back.

CS2 takes one half for itself: while it runs, `cs2-shield` limits `user.slice` to the other one. Then there is no half
to give away, and 24 simulations of the idle class filled the one that was left: three builds in seven minutes lost
8 to 28 s each, and the tests of wsg-grabber took 67 s with 41 s of work (2027-01-02). So the work behind the builds
keeps to the last third of the cores that are left while a build is held, and the builds may use all of them.
"""

from __future__ import annotations

import os
import time
from collections.abc import Hashable, Mapping
from dataclasses import dataclass
from pathlib import Path

PROC = Path("/proc")
CPUS = Path("/sys/devices/system/cpu")
MANAGER = Path(f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service")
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


def allowed() -> Cpus:
    """Return the CPUs that the groups above this user's programs leave them; empty when nothing limits them."""
    for top in (MANAGER, *MANAGER.parents):  # only a group with the cpuset controller has the file
        if text := _read(top / "cpuset.cpus.effective"):
            return cpu_list(text)
    return frozenset()


def last_cores(cpus: Cpus) -> Cpus:
    """Return both threads of the last third of the cores in `cpus`, one core at least."""
    cores = {cpu_list(_read(CPUS / f"cpu{cpu}/topology/thread_siblings_list")) & cpus or {cpu} for cpu in cpus}
    ordered = sorted(map(frozenset, cores), key=min)
    return frozenset().union(*ordered[-max(1, len(ordered) // 3) :])


def _load(pieces: list[Piece], count: int) -> list[float]:
    return [sum(p.size for p in pieces if p.half == i) for i in range(count)]


def place(pieces: list[Piece], count: int, *, company: bool = False) -> None:
    """Give each piece its half: it keeps the one it has, unless one move evens the halves out.

    `company`: other work runs behind the pieces, so one alone keeps to a half, too.
    """
    if len(pieces) < 2 and not company:  # noqa: PLR2004 - nothing to keep apart
        for piece in pieces:
            piece.half = None
        return
    load = _load(pieces, count)
    for piece in sorted((p for p in pieces if p.half is None), key=lambda p: -p.size):
        piece.half = load.index(min(load))
        load[piece.half] += piece.size
    full, free = load.index(max(load)), load.index(min(load))
    gap = load[full] - load[free]
    after = {abs(gap - 2 * p.size): p for p in pieces if p.half == full and p.size > 0}
    if after and min(after) + MOVE <= gap:
        after[min(after)].half = free


def aside(pieces: list[Piece], count: int, half: int | None) -> int:
    """Return the half for the work behind the pieces: the one they use least; `half`, its last one, if about as free."""
    load = _load(pieces, count)
    free = load.index(min(load))
    return free if half is None or load[half] - load[free] >= MOVE else half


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


def background() -> frozenset[int]:
    """Return the processes in the slices, and the groups right below one, that get only the CPU time nothing else wants."""
    paths = (path for depth in ("*.slice", "*.slice/*") for path in MANAGER.glob(f"{depth}/cpu.idle"))
    idle = [path.parent for path in paths if _read(path).strip() == "1"]
    return frozenset(int(pid) for top in idle for path in top.rglob("cgroup.procs") for pid in _read(path).split())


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
        self._behind: int | None = None  # the half of the work behind the builds; None: all threads
        self._ours = {self.all, *self.groups, *map(last_cores, self.groups)}  # a thread on other CPUs chose them itself

    def look(self, builds: Mapping[Hashable, tuple[frozenset[int], float]], now: float | None = None) -> None:
        """Place every held build (its pids and CPU seconds) and every emulator, and pin their threads."""
        if len(self.groups) < 2:  # noqa: PLR2004 - one cache for all
            return
        now = time.monotonic() if now is None else now
        if now >= self._scan:
            self._scan, self._emulators = now + SCAN, emulators()
        seen = {key: (pids, cpu, NEED) for key, (pids, cpu) in builds.items()}
        seen |= {f"emulator {p}": (frozenset({p}), _used(p), 0.0) for p in self._emulators if (PROC / str(p)).exists()}
        ours = self._ours
        for key in [key for key in self._pieces if key not in seen]:
            pin(self._pieces.pop(key).pids, self.all, ours)  # what lives on after the build is no part of it
        for key, (pids, cpu, least) in seen.items():
            piece = self._pieces.setdefault(key, Piece(pids, cpu, now, least))
            piece.look(pids, cpu, now)
        behind, pieces = background(), list(self._pieces.values())
        company = bool(behind and builds)
        free = allowed()
        left = [half & free for half in self.groups if half & free]
        if len(left) == 1:  # a game has the other half
            small = last_cores(left[0])
            self._ours |= {left[0], small}
            for piece in pieces:
                pin(piece.pids, self.all, ours)  # the kernel keeps it to what is left
            pin(behind, small if company else self.all, ours)
            return
        place(pieces, len(self.groups), company=company)
        self._behind = aside(pieces, len(self.groups), self._behind) if company else None
        for pids, half in [*((p.pids, p.half) for p in pieces), (behind, self._behind)]:
            pin(pids, self.all if half is None else self.groups[half], ours)
