"""How many builds may run at once beside each build, so that none goes over 60 s for the others (d2c43923).

Three builds at once each take 29 % longer than one with the PC to itself, two with a half of the processor
each 5 % (`halves`, 2026-12-27). A build of 40 s has room for that, one of 55 s has not: of 118 builds that
other work pushed over 60 s on 26 and 27 December, 104 take 45 to 60 s alone. So the board remembers how long
each build would take alone (`contention.Meter`), and `STEPS` says in how much company it may run. What a held build
ran so far counts like a past run: nobody had timed kartka's coverage run, and after 150 s of it a build of 52 s was
still let in beside it and took 69 (2027-01-01). Once it runs for longer than any company allows, its own use of the
CPUs decides: one that only waits (an app driven by a program, 0.3 CPUs for 6 min) kept 16 builds in the queue.

While a game has half the cores the builds share the other six, and a pair there costs each more than 5 %: two test
runs of cs2-coach took 14 and 20 % longer (2027-01-02), and with a busy disk pairs took up to 60 %. So then only builds
that are known to be short pair up (`GAME_STEPS`).

Work that is no build counts too: an app window, an emulator, kuhy's own upgrade. Three builds beside one that
compiled on 5 to 10 CPUs took 82 s for 23 s of work. A build uses `NEED` CPUs on average, so the PC holds as
many as its free cores can feed (threads of one core share it: 24 threads are 12 cores). A full disk holds
one: the SSD slows itself down when it is hot, and each read then takes ten times as long. That is too late for the
builds that run by then, so a hot SSD (`diskshare.Heat`) that is busy half of the time holds one too: 30 of 57 builds
that waited for the disk past 60 s started on such a one (2026-12-27 to 2027-01-02).

A deploy restarts the board. On 2027-01-02 that took longer than the 12 s its file was good for, and two builds went in
beside a third: one of 59 s took 126. So the file is good for `FRESH`, longer than a restart takes, and a new server
goes by what the old one said of the PC until it has looked for `LEAST` itself.

`Company.look()` runs with each look of the hold ceiling and writes `buildroom.MOST` for the queue
(`wait_turn` in the wrapper, `buildqueue._short`): `<good until> <most for the PC> <ticket>:<pid>=<most> ...`.
No server, no fresh file: the queue goes by its slots and the memory alone. A build that runs is never
stopped, and the only one always goes.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl import atomic

from . import buildroom, heavybuild
from .buildticket import WIDE
from .diskshare import BLOCK, Heat, disk_of
from .files import read_json
from .halves import NEED, allowed, cpu_list

if TYPE_CHECKING:
    from collections.abc import Hashable, Iterable, Mapping

    from .buildticket import Ticket
    from .contention import Meter

PROC = Path("/proc")
CPUS = Path("/sys/devices/system/cpu")
TICK = os.sysconf("SC_CLK_TCK")
MANY = 3  # builds at once at most (the slots)
UNKNOWN = 2  # for a build nobody has timed yet
STEPS = ((45.0, MANY), (53.0, 2))  # under so many s alone: in this much company (45 * 1.29, 53 * 1.05 < 60)
GAME_STEPS = ((45.0, 2),)  # while a game has half the cores (45 * 1.3 < 60); an unknown build goes alone then
LIGHT = 1.0  # CPUs: a long build that uses fewer on average slows nobody down
TIMES = "build-times.json"  # under the run root: build -> the s its last runs would have taken alone
RUNS = 5  # runs kept of each build: the slowest counts, as a second run may find most of its work done
SHORTEST = 10.0  # s: a run that ended sooner says nothing, it failed
BLIND = 5.0  # s nobody measured: such a run says too little
BUILDS = 500  # kept in `TIMES`
FRESH = 60  # s the file is good for: a restart of the board, and some looks of the hold ceiling
WINDOW = 15.0  # s the use of the PC is averaged over
LEAST = 6.0  # s of it at least, before it says anything
BUSY, SLOW = 0.9, 1.0  # share of the time, ms per request: from here the disk is full (cool: 0.2 to 0.6 ms)
HALF = 0.5  # share of the time: a hot disk that is busy for so long is full
FILE = re.compile(r"[/\\]|\.\w+$")


def kind(command: str) -> str:
    """Return what a command builds, the same for each run: no paths, files, numbers or values of flags."""
    words = command.split()
    if len(command) >= WIDE:
        words = words[:-1]  # the ticket cut it
    names = [words[0].rsplit("/", 1)[-1]] if words else []
    for word in words[1:]:
        if word.startswith("-"):
            names.append(word.partition("=")[0])
        elif not FILE.search(word) and not word.isdigit():
            names.append(word)
    return " ".join(names)


def build_of(ticket: Ticket) -> str | None:
    """Return the name a build is remembered by: its repo, folder and kind; None when it is gone.

    Outside a repo the folder alone names it: the apps of design-gallery are copies without git, and a test run of
    172 s there got company each time, as nobody knew it (2027-01-02).
    """
    here = PROC / str(ticket.pid) / "cwd"
    repo = heavybuild.repo_in(here)
    if repo is None:
        try:
            return f"{here.readlink()} {kind(ticket.command)}"
        except OSError:
            return None
    return f"{repo}/{heavybuild.git(here, 'rev-parse', '--show-prefix') or ''} {kind(ticket.command)}"


def cores() -> int:
    """Return the number of cores the builds may use: the threads of one share it, and a game takes half of them."""
    paths = CPUS.glob("cpu[0-9]*/topology/thread_siblings_list")
    every, free = {cpu_list(path.read_text(encoding="utf-8")) for path in paths}, allowed()
    return sum(1 for core in every if core & free or not free) or os.cpu_count() or 1


def game() -> bool:
    """Return whether something took cores from the builds: only a game of kuhy's does."""
    free = allowed()
    return bool(free) and len(free) < len(list(CPUS.glob("cpu[0-9]*/topology")))


def _said(root: Path) -> int:
    """Return how many builds the PC held when the board last said so, `MANY` when it never did."""
    try:
        most = int((root / buildroom.MOST).read_text(encoding="utf-8").split()[1])
    except OSError, ValueError, IndexError:
        return MANY
    return min(MANY, max(1, most))


class Use:
    """What the work that is no build uses of the CPUs, and how full the disk is, over the last `WINDOW` s."""

    def __init__(self, disk: str | None, most: int = MANY) -> None:
        """`disk`: the `major:minor` of the disk the builds use; `most`: what to say until we looked long enough."""
        self._most = most
        self._stat = None if disk is None else BLOCK / disk / "stat"
        self._heat = Heat(disk)
        self._builds: dict[Hashable, float] = {}
        self._own = 0.0  # CPU s all builds used while we looked
        self._seen: deque[tuple[float, ...]] = deque()

    def look(self, now: float, builds: Mapping[Hashable, float]) -> int:
        """Return how many builds the PC holds; `builds` are the CPU s each held one used so far."""
        self._own += sum(max(0.0, cpu - self._builds.get(key, 0.0)) for key, cpu in builds.items())
        self._builds = dict(builds)
        total = (PROC / "stat").read_text(encoding="utf-8").partition("\n")[0]
        ticks = [int(word) for word in total.split()[1:9]]
        others = (sum(ticks) - ticks[3] - ticks[4]) / TICK - self._own  # all but idle and waiting for a disk
        self._seen.append((now, others, *self._disk()))
        while now - self._seen[0][0] > WINDOW:
            self._seen.popleft()
        span, used, asked, waited, busy = (b - a for a, b in zip(self._seen[0], self._seen[-1], strict=True))
        hot = self._heat.hot()
        if span >= LEAST:
            share = busy / (span * 1000)
            full = (share >= BUSY and waited >= SLOW * asked) or (hot and share >= HALF)
            self._most = 1 if full else min(MANY, max(1, round((cores() - used / span) / NEED)))
        return self._most

    def _disk(self) -> tuple[int, int, int]:
        """Return the requests of the disk so far, the ms they took added up, and the ms it was busy."""
        if self._stat is None:
            return 0, 0, 0
        words = [int(word) for word in self._stat.read_text(encoding="utf-8").split()]
        return words[0] + words[4], words[3] + words[7], words[9]


class Company:
    """Writes the file the queue goes by, and remembers how long the builds take."""

    def __init__(self, root: Path) -> None:
        """`root`: the run root, on the disk the builds use."""
        self._root = root
        self._use = Use(disk_of(root), _said(root))
        self._steps, self._unknown = STEPS, UNKNOWN
        self._names: dict[tuple[int, int], str | None] = {}
        found = read_json(root / TIMES)
        self._times: dict[str, list[float]] = found if isinstance(found, dict) else {}

    def look(self, live: Iterable[Ticket], builds: Mapping[Hashable, float], ran: Mapping[Hashable, Meter]) -> None:
        """Say for each live ticket how many builds may run with it.

        `builds`: the CPU s of the held ones; `ran`: how each of them did so far.
        """
        self._steps, self._unknown = (GAME_STEPS, 1) if game() else (STEPS, UNKNOWN)
        tickets, now = {(t.seq, t.pid): t for t in live}, time.time()
        self._names = {k: self._names[k] if k in self._names else build_of(t) for k, t in tickets.items()}
        words = [f"{now + FRESH:.0f}", str(self._use.look(now, builds))]
        words += [f"{buildroom.said_as(t)}={self._most(key, t, ran.get(key))}" for key, t in tickets.items()]
        atomic.write_text(self._root / buildroom.MOST, " ".join(words) + "\n", durable=False)

    def _most(self, key: tuple[int, int], ticket: Ticket, ran: Meter | None) -> int:
        if buildroom.whole(ticket):
            return 1
        runs = self._times.get(self._names[key] or "")
        so_far = ran.alone if ran else 0.0
        if ran and so_far >= self._steps[-1][0]:
            return UNKNOWN if ran.cpu < LIGHT * so_far else 1
        longest = max(so_far, *runs) if runs else so_far
        most = next((most for limit, most in self._steps if longest < limit), 1)
        return most if runs else min(self._unknown, most)

    def ended(self, ticket: Ticket, meter: Meter) -> None:
        """Remember how long a build that ended would have taken alone."""
        name = self._names.get((ticket.seq, ticket.pid))
        if name is None or meter.wall < SHORTEST or meter.unknown > BLIND:
            return
        runs = [*self._times.pop(name, []), round(meter.alone, 1)][-RUNS:]
        self._times = {**dict(list(self._times.items())[1 - BUILDS :]), name: runs}  # the newest build last
        atomic.write_text(self._root / TIMES, json.dumps(self._times, indent=1) + "\n", durable=False)
