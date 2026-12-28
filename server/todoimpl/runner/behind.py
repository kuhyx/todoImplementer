"""Put what a session from a terminal computes behind the held builds (d2c43923).

A `claude` that kuhy starts in a terminal is a scope of `app.slice`, next to his own programs: CPU weight 100,
the board's cards 20, a build through `capped.sh` 1. None of the board's limits reach there. On 2026-12-28 a
`gitleaks` of such a session used 17.7 of the 24 threads, and a build of 11 s took 60 s; twenty minutes later its
image models used 12. That one session used more CPU in the morning than all cards.

`Behind.look()` runs with each look of the hold ceiling. While a build is held, a command of such a session that
uses `FULL` CPUs in two windows in a row goes to `GROUP`, a group of the kernel's idle class: it gets all that
nothing else wants, and `halves` keeps it off the cores of the builds. The whole command goes, from the shell that
`claude` started down, as a compile is a thousand short processes; so one window is not enough: the kernel adds
what an ended build used to its parent at once. `claude` itself never goes, nor does a program of kuhy's own: only
what is below a `claude` counts. A build that starts below a moved command goes back to its session. The cards'
own commands stay where they are: their slice caps their memory.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import TYPE_CHECKING

from .halves import MANAGER

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable

PROC = Path("/proc")
TERMINALS = "app.slice"
GROUP = "todoimplbehind.slice"  # `halves` finds it by its end and its `cpu.idle`
PROCS = "cgroup.procs"
TICK = os.sysconf("SC_CLK_TCK")
FULL = 2.0  # CPUs
WINDOW = 3.0  # s at least; it ends with the next look
USED = slice(11, 15)  # utime stime cutime cstime, after the `)` that closes the command name


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:  # the process or its group is gone
        return ""


def _pids(group: Path) -> list[int]:
    return [int(pid) for pid in _read(group / PROCS).split()]


def _stat(pid: int) -> tuple[int, int]:
    """Return a process's parent and the clock ticks it used, with those of its ended children."""
    fields = _read(PROC / str(pid) / "stat").rpartition(")")[2].split()
    return (int(fields[1]), sum(map(int, fields[USED]))) if len(fields) > USED.stop else (0, 0)


def _session(pid: int) -> bool:
    return Path(_read(PROC / str(pid) / "cmdline").partition("\0")[0]).name == "claude"


def _write(group: Path, pid: int) -> None:
    (group / PROCS).write_text(f"{pid}\n", encoding="utf-8")


class Behind:
    """Moves the commands; `manager` (the group of kuhy's systemd) and `clock` are the tests' seams."""

    def __init__(self, manager: Path = MANAGER, clock: Callable[[], float] = time.monotonic) -> None:
        """Look at the terminals below `manager`."""
        self._manager, self._clock, self.write = manager, clock, _write
        self._at = clock()
        self._seen: dict[int, int] = {}  # the shell of a command -> the ticks it had used at `_at`
        self._busy: set[int] = set()  # the shells that were busy in the window before

    def look(self, builds: Collection[int]) -> None:
        """Move what computes now; `builds` are all processes of the held builds."""
        for pid in set(_pids(self._manager / GROUP)).intersection(builds):
            if (home := self._home(pid)) is not None:
                self._move([pid], home)
        now = self._clock()
        if (passed := now - self._at) < WINDOW:
            return
        commands = self._commands(frozenset(builds)) if builds else {}
        seen = {top: ticks for top, (ticks, _) in commands.items()}
        busy = {top for top, ticks in seen.items() if ticks - self._seen.get(top, ticks) >= FULL * TICK * passed}
        for top in busy & self._busy:
            self._move(commands[top][1], self._manager / GROUP)
        self._at, self._seen, self._busy = now, seen, busy

    def _commands(self, builds: frozenset[int]) -> dict[int, tuple[int, list[int]]]:
        """Return each command of the terminals' sessions: its first process, the ticks it used, its processes."""
        found = {}
        for scope in (self._manager / TERMINALS).glob("*.scope"):
            pids = _pids(scope)
            sessions = {pid for pid in pids if _session(pid)}
            if not sessions:
                continue
            stats = {pid: _stat(pid) for pid in pids}
            kids: dict[int, list[int]] = {}
            for pid, (parent, _) in stats.items():
                if pid not in sessions and pid not in builds:
                    kids.setdefault(parent, []).append(pid)
            for top in (kid for session in sessions for kid in kids.get(session, [])):
                tree = [top]
                for pid in tree:  # it grows while it is read
                    tree.extend(kids.get(pid, []))
                found[top] = sum(stats[pid][1] for pid in tree), tree
        return found

    def _home(self, pid: int) -> Path | None:
        """Return the group of the session that `pid` runs below."""
        while (pid := _stat(pid)[0]) > 1:
            if _session(pid):
                return self._manager / _read(PROC / str(pid) / "cgroup").strip().partition(f"/{self._manager.name}/")[2]
        return None

    def _move(self, pids: Iterable[int], group: Path) -> None:
        try:
            if group.name == GROUP and not group.is_dir():
                group.mkdir()
            if group.name == GROUP:
                (group / "cpu.idle").write_text("1", encoding="utf-8")
        except OSError:  # no such class here: then nothing goes there
            return
        for pid in pids:
            try:
                self.write(group, pid)
            except OSError:  # it is gone
                continue
