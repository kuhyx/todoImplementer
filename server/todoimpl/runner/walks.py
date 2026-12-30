"""Take a walk over many files out of its card's group, so that the disk limit holds while the card builds.

The kernel limits the disk per group, and the group of a held build has no limit (`diskshare`). A card with
many agents builds nearly all the time: its `find /` ran for 15 minutes beside its builds, with 16,000 reads
per second and the disk 100 % busy, and the builds of four cards waited 10 to 26 s each for the disk
(2026-12-27).

`Walks.look()` runs with each look of the hold ceiling. A process of a card that is no part of a held build
and reads `FAST` or more in two windows in a row goes to `GROUP`, which always has the limit. One window is
not enough: the kernel adds what an ended child read to its parent at once, so a shell whose build just
ended looks fast in one. All walks share the group: two together read no more than one. A moved process
keeps its parent, its terminal and its signals. The session's own `claude` never goes: all that it starts
later would follow. A build that starts below a moved process goes back to its card.

A search (`SEARCHES`) goes to the group of the searches instead, which has a lower limit (`search`). So does one of a
`claude` that kuhy started himself: that runs in `app.slice`, where the board limits nothing, and its shell has
no `search.py`. On 2026-12-30 two of those read more than all cards together. His own `find` in a terminal stays.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

from .search import GROUP as SEARCH

if TYPE_CHECKING:
    from collections.abc import Callable, Collection

PROC = Path("/proc")
SLICE = "todoimpl.slice"
GROUP = "todoimpl-walks"  # no `.scope`: it is no unit of a card (`deadwait`)
BEHIND = "todoimpl-behind"  # what computes behind the builds (`behind`): it has the disk limit there, too
PROCS = "cgroup.procs"
TERMINALS = "app.slice"
SEARCHES = frozenset({"bfs", "ugrep", "find", "grep", "egrep", "fgrep", "rg"})  # Claude Code's `find` is `bfs`
# Bytes per second: 1,000 small reads. Low, as six walks at once read 25,000 per second and only one of them
# more than 5,000; and one that moves only gets the limit that its card has whenever it does not build.
FAST = 4_000_000
WINDOW = 3.0  # s at least; it ends with the next look


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:  # the process or its group is gone
        return ""


def group_of(pid: int) -> str | None:
    """Return the name of the group below the board's slice that a process runs in."""
    names = _read(PROC / str(pid) / "cgroup").strip().split("/")
    below = names[names.index(SLICE) + 1 :] if SLICE in names else []
    return below[0] if below else None


def _bytes(pid: int) -> int | None:
    """Return what a process read from the disk so far; None when it is gone."""
    for line in _read(PROC / str(pid) / "io").splitlines():
        if line.startswith("read_bytes: "):
            return int(line.split()[1])
    return None


def _parent(pid: int) -> int:
    fields = _read(PROC / str(pid) / "stat").rpartition(")")[2].split()
    return int(fields[1]) if len(fields) > 1 else 0


def _name(pid: int) -> str:
    return Path(_read(PROC / str(pid) / "cmdline").partition("\0")[0]).name


def _session(pid: int) -> bool:
    return _name(pid) == "claude"


def _below_session(pid: int) -> bool:
    while (pid := _parent(pid)) > 1:
        if _session(pid):
            return True
    return False


class Walks:
    """Moves the walks; `clock` is the tests' seam."""

    def __init__(self, folder: Path, clock: Callable[[], float] = time.monotonic) -> None:
        """`folder`: the group of the board's slice."""
        self.folder, self._clock = folder, clock
        self._at = clock()
        self._seen: dict[int, int] = {}  # pid -> the bytes it had read at `_at`
        self._fast: set[int] = set()  # the pids that were fast in the window before

    def look(self, builds: Collection[int]) -> None:
        """Move what walks now; `builds` are all processes of the held builds."""
        for pid in builds:
            if group_of(pid) in {GROUP, SEARCH} and (home := self._home(pid)) is not None:
                self._move(pid, home)
        now = self._clock()
        if (passed := now - self._at) < WINDOW:
            return
        seen = {pid: read for pid in self._pids() if (read := _bytes(pid)) is not None}
        fast = {pid for pid, read in seen.items() if read - self._seen.get(pid, read) >= FAST * passed}
        for pid in (fast & self._fast).difference(builds):
            if not _session(pid):
                self._move(pid, SEARCH if _name(pid) in SEARCHES else GROUP)
        self._at, self._seen, self._fast = now, seen, fast

    def _pids(self) -> list[int]:
        groups = (path for path in self.folder.iterdir() if path.is_dir() and path.name not in {GROUP, BEHIND, SEARCH})
        found = [int(pid) for group in groups for pid in _read(group / PROCS).split()]
        scopes = (self.folder.parent / TERMINALS).glob("*.scope")
        his = (int(pid) for scope in scopes for pid in _read(scope / PROCS).split())
        return found + [pid for pid in his if _name(pid) in SEARCHES and _below_session(pid)]

    @staticmethod
    def _home(pid: int) -> str | None:
        """Return the group of the nearest process above `pid` that is in another one."""
        while (pid := _parent(pid)) > 1:
            if (group := group_of(pid)) not in {GROUP, BEHIND, SEARCH}:
                return group
        return None

    def _move(self, pid: int, group: str) -> None:
        target = self.folder / group
        try:
            if group in {GROUP, SEARCH}:
                target.mkdir(exist_ok=True)
            (target / PROCS).write_text(f"{pid}\n", encoding="utf-8")
        except OSError:  # the process is gone, or its card's group
            return
