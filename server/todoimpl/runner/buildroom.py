"""What a build of the queue (buildqueue.py) needs and may still take, the same rules as buildlock_room.sh.

A running build counts for as long as it runs with its most, less what its processes hold now. A `flutter test`
in parts takes its most a minute or more after its start: a rule that forgot it after 25 s let four start side by
side, and they took 17 GB of the board's 18 (2026-12-24).
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import TYPE_CHECKING

from .buildticket import SINCE
from .flutter_parts import COMPILER_MB, MAX_PARTS, PART_MB, TESTER_MB

if TYPE_CHECKING:
    from collections.abc import Iterable

    from .buildticket import Ticket

PROC = Path("/proc")
GROWS = 25.0  # s after its start until a build's processes say what it takes at its most (the wrapper's GROWS)
BOARD_GROWS = 120.0  # s a board check counts as growing: its ticket names the server, whose tree is not the build's
TESTS = re.compile(r"(^|[ /])flutter (.* )?test( |$)")
PAGES = (1 << 20) // os.sysconf("SC_PAGE_SIZE")  # in one MB
PARTS = re.compile(r"[^\0]*/flutter_run\0parts\0|(?:[^\0]*\0){0,3}[^\0]*/flutter_parts\.py\0")  # of a command line
MOST = "build.most"  # under the run root: how many builds may run at once with each ticket (company.py)
SLOTS_ONLY = 99  # nobody says so: the slots and the memory alone count
WHOLE = re.compile(r"(^|[ /])(ninja( |$)|cmake .*(--build|vcpkg|VCPKG))")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:  # the process is gone
        return ""


def took(pid: int) -> tuple[int, int]:
    """Return the private MB (resident less shared) of `pid` and all below it, and its flutter runs in parts."""
    pages = runs = 0
    todo = [pid]
    while todo:
        at = PROC / str(todo.pop())
        if len(sizes := _read(at / "statm").split()) > 2:
            pages += int(sizes[1]) - int(sizes[2])
        kids = [int(kid) for task in (at / "task").glob("*") for kid in _read(task / "children").split()]
        if kids and PARTS.match(_read(at / "cmdline")):
            runs = len(kids)
        todo += kids
    return pages // PAGES, runs


def _suite(command: str) -> bool:
    """Say whether this `flutter test` may run in parts: one that names its files takes up to 2 GB, as one run."""
    return TESTS.search(command) is not None and "_test.dart" not in command


def whole(found: Ticket) -> bool:
    """Say whether a build fills every CPU by itself: a C++ build with a job per thread (`whole` in the wrapper).

    It runs with no other build. One in a `capped.sh` scope has 2.4 CPUs, so it may.
    """
    return WHOLE.search(found.command) is not None and "/capped-" not in _read(PROC / str(found.pid) / "cgroup")


def said_as(found: Ticket) -> str:
    """Return the name of a ticket in `MOST`: a number comes back once the queue is empty, so its pid too."""
    return f"{found.seq:012d}:{found.pid}"


def most(base: Path, live: Iterable[Ticket]) -> int:
    """Return how many builds may run at once with all of these among them (`with_most` in the wrapper)."""
    until, pc, *each = (*_read(base / MOST).split(), "", "")
    if not until.isdigit() or int(until) < time.time() or not pc.isdigit():
        return SLOTS_ONLY
    said = dict(word.split("=", 1) for word in each if "=" in word)
    return min([int(pc), *(int(said.get(said_as(found), 1)) for found in live)])  # 1: the board has not seen it yet


def needs(command: str) -> int:
    """Return the MB a new build needs free beside others."""
    return 5000 if _suite(command) else 3000


def grows(found: Ticket) -> int:
    """Return the MB a live build or a waiter may still take."""
    most = 8000 if _suite(found.command) else 3000
    if found.state == "wait":
        return most
    now = time.time()
    if found.board:
        return most if found.since > _at(now - BOARD_GROWS) else 0
    used, runs = took(found.pid)
    if found.since <= _at(now - GROWS):
        shared = COMPILER_MB + MAX_PARTS * TESTER_MB  # one run in parts: they share its compiler
        most = {0: 3000, 1: shared}.get(runs, runs * PART_MB)
    return max(0, most - used)


def _at(when: float) -> str:
    return time.strftime(SINCE, time.localtime(when))
