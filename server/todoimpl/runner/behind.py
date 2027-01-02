"""Put what a session computes besides its builds behind the held builds (d2c43923).

A `claude` that kuhy starts in a terminal is a scope of `app.slice`, next to his own programs: CPU weight 100,
the board's cards 20, a build through `capped.sh` 1. None of the board's limits reach there. On 2026-12-28 a
`gitleaks` of such a session used 17.7 of the 24 threads, and a build of 11 s took 60 s; twenty minutes later its
image models used 12. That one session used more CPU in the morning than all cards.

`Behind.look()` runs with each look of the hold ceiling. While a build is held, a command of such a session that
uses `FULL` CPUs in two windows in a row goes to `GROUP`, a group of the kernel's idle class: it gets all that
nothing else wants, and `halves` keeps it off the cores of the builds. The whole command goes, from the shell that
`claude` started down, as a compile is a thousand short processes; so one window is not enough: the kernel adds
what an ended build used to its parent at once. `claude` itself never goes, nor does a program of kuhy's own: only
what is below a `claude` counts. A build that starts below a moved command goes back to its session.

The cards' commands go the same way, to `CARDS`, a group of that class inside the board's slice, so its memory limit
still holds. On 2026-12-29 a test of a card left 36 endless loops behind: 18 CPUs for 11 minutes. They reached the
CPU quota of that slice in 98 % of its periods, so every card stood still, and a build of 9 s took 73 s. So `CARDS` gets
`MOST` CPUs at most, as the side jobs do. All that the commands of one terminal left running (`_orphan`) counts as one:
each of those loops had half a CPU. Of these only what computes goes: an `adb` server that another card started
serves all. What a command of a session in a terminal left running counts the same way, known by `OF_CLAUDE`: on
2027-01-02 a script started with `&` ran 48 game simulations beside the builds at full weight. An emulator stays where it is: `halves` gives it a place of its own. So does what a turn without a terminal runs: Cancel ends its group.

A build goes back to the group its command came from. Only this process knows that, and a deploy restarts it: on
2027-01-02 a script that had gone behind started all its test runs there, on two cores of the idle class, and after
each restart they stayed: 62 s for 43 s of work. So a build whose group nobody knows, or is gone, goes to `BUILDS`.

The idle class is for the CPU alone. Until 2027-01-02 `GROUP` had five times the disk weight of all builds together,
and a test run in it that wrote 165 MB/s went before them, so both groups get `LAST` too.

Chromium leaves the group it starts in: it asks systemd for a scope of its own in `app.slice`, with weight 100. On
2026-12-30 a card rendered with 8 of them. Its command was behind, they were not: 5 CPUs went before the builds, and
three builds took over 60 s. So such a browser (`_strays`) counts as a part of the command above it and goes where that
is. Only one without a window: any other may be kuhy's own, opened from a session.
"""

from __future__ import annotations

import contextlib
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from .halves import EMULATOR, MANAGER
from .walks import BEHIND, SLICE
from .walks import GROUP as WALKS

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Iterator

PROC = Path("/proc")
TERMINALS = "app.slice"
GROUP = "todoimplbehind.slice"  # `halves` finds it by its end and its `cpu.idle`
CARDS = f"{SLICE}/{BEHIND}"
BUILDS = f"{SLICE}/todoimpl-builds"  # of level weight, for a held build that has no group to go back to
SCOPES = "tmux-spawn-*.scope"  # the terminals of the cards
MOST = "800000 100000"  # `cpu.max` of `CARDS`: 8 CPUs, as `deploy/todoimpl-side.slice` has
LAST = "1"  # `io.weight`, the kernel's lowest; a new group has 100, and the board's slice with every build in it 20
PROCS = "cgroup.procs"
TICK = os.sysconf("SC_CLK_TCK")
FULL = 2.0  # CPUs
IDLE = 0.1  # a part of a busy command that used less than this share of the average stays
WINDOW = 3.0  # s at least; it ends with the next look
HEADLESS = "--headless"
OF_CLAUDE = "CLAUDECODE=1"  # in the environment of all that a `claude` starts
USED = slice(11, 15)  # utime stime cutime cstime, after the `)` that closes the command name


class _Command(NamedTuple):
    """What a session, or a command of it that ended, runs."""

    ticks: int  # it used so far
    tree: list[int]  # its processes
    goes: str  # the group for it
    counts: int | Path  # the commands that count as one: itself, or the group it was left in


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


def _emulator(pid: int) -> bool:
    return _read(PROC / str(pid) / "comm").startswith(EMULATOR)


def _above(pid: int) -> Iterator[int]:
    """Give the processes above `pid`, the nearest first."""
    while (pid := _stat(pid)[0]) > 1:
        yield pid


def _orphan(parent: int) -> bool:
    """Tell whether a process with this parent outlived the one that started it: systemd takes those over."""
    return _read(PROC / str(parent) / "comm").strip() == "systemd"


def _claudes(pid: int) -> bool:
    return OF_CLAUDE in _read(PROC / str(pid) / "environ").split("\0")


def _write(group: Path, pid: int) -> None:
    (group / PROCS).write_text(f"{pid}\n", encoding="utf-8")


class Behind:
    """Moves the commands; `manager` (the group of kuhy's systemd) and `clock` are the tests' seams."""

    def __init__(self, manager: Path = MANAGER, clock: Callable[[], float] = time.monotonic) -> None:
        """Look at the terminals below `manager`."""
        self._manager, self._clock, self.write = manager, clock, _write
        self._at = clock()
        self._seen: dict[int, int] = {}  # the shell of a command -> the ticks it had used at `_at`
        self._busy: set[int | Path] = set()  # the commands that were busy in the window before
        self._homes: dict[int, Path] = {}  # a moved process -> the group it came from

    def look(self, builds: Collection[int]) -> None:
        """Move what computes now; `builds` are all processes of the held builds."""
        moved = {pid: group for group in (GROUP, CARDS) for pid in _pids(self._manager / group)}
        self._homes = {pid: home for pid, home in self._homes.items() if pid in moved}
        for pid, group in moved.items():
            back = pid in builds or (group == CARDS and _emulator(pid))
            if back:
                home = self._home(pid)
                self._move([pid], home if home and home.is_dir() else self._manager / BUILDS)
        for browser, pids in (self._strays() if moved else {}).items():
            line = [browser, *_above(browser)]
            if (group := next((moved[pid] for pid in line if pid in moved), None)) and not set(line) & set(builds):
                self._move(pids, self._manager / group)
        now = self._clock()
        if (passed := now - self._at) < WINDOW:
            return
        commands = self._commands(frozenset(builds)) if builds else {}
        used = {top: one.ticks - self._seen.get(top, one.ticks) for top, one in commands.items()}
        parts: dict[int | Path, list[int]] = {}
        for top, one in commands.items():
            parts.setdefault(one.counts, []).append(top)
        busy = {key for key, tops in parts.items() if sum(used[top] for top in tops) >= FULL * TICK * passed}
        for key in busy & self._busy:
            fair = sum(used[top] for top in parts[key]) / len(parts[key])
            for one in (commands[top] for top in parts[key] if used[top] >= IDLE * fair):
                self._homes |= {pid: self._group(pid) for pid in one.tree}
                self._move(one.tree, self._manager / one.goes)
        seen = {top: one.ticks for top, one in commands.items()}
        self._at, self._seen, self._busy = now, seen, busy

    def _commands(self, builds: frozenset[int]) -> dict[int, _Command]:
        """Return each command of the sessions by its first process."""
        found = {}
        strays = [pid for pids in self._strays().values() for pid in pids]
        for scope in (self._manager / TERMINALS).glob("*.scope"):
            found |= self._below(_pids(scope), builds, GROUP, strays)
        # One look at all cards: a walk of a session is in the group of the walks (`walks`).
        board = self._manager / SLICE
        cards = [pid for scope in (*board.glob(SCOPES), board / WALKS) for pid in _pids(scope)]
        return found | self._below(cards, builds, CARDS, strays)

    def _strays(self) -> dict[int, list[int]]:
        """Return the processes of each browser without a window that has a scope of its own, by its first one."""
        found = {}
        for scope in (self._manager / TERMINALS).glob("*.slice/*.scope"):
            first = scope.stem.rpartition("-")[2]  # `app-org.chromium.Chromium-1393519.scope`
            if first.isdigit() and HEADLESS in _read(PROC / first / "cmdline"):
                found[int(first)] = _pids(scope)
        return found

    def _below(self, pids: list[int], builds: frozenset[int], group: str, strays: list[int]) -> dict[int, _Command]:
        sessions = {pid for pid in pids if _session(pid)}
        if not sessions and group == GROUP:
            return {}  # a program of kuhy's own
        stats = {pid: _stat(pid) for pid in pids}
        kids: dict[int, list[int]] = {}
        for pid, (parent, _) in stats.items():
            if pid not in sessions and pid not in builds and not (group == CARDS and _emulator(pid)):
                kids.setdefault(parent, []).append(pid)
        tops: dict[int, int | Path] = {kid: kid for session in sessions for kid in kids.get(session, [])}
        left = (kid for parent in kids.keys() - stats.keys() if _orphan(parent) for kid in kids[parent])
        tops |= {pid: self._group(pid) for pid in left if group == CARDS or _claudes(pid)}
        for pid in strays:  # after `left`: one whose command has ended may be anybody's
            stats[pid] = _stat(pid)
            if pid not in builds:
                kids.setdefault(stats[pid][0], []).append(pid)
        found = {}
        for top, counts in tops.items():
            tree = [top]
            for pid in tree:  # it grows while it is read
                tree.extend(kids.get(pid, []))
            found[top] = _Command(sum(stats[pid][1] for pid in tree), tree, group, counts)
        return found

    def _group(self, pid: int) -> Path:
        return self._manager / _read(PROC / str(pid) / "cgroup").strip().partition(f"/{self._manager.name}/")[2]

    def _home(self, pid: int) -> Path | None:
        """Return the group of the session that `pid` runs below, else the one its command came from."""
        came = self._homes.get(pid)
        while (pid := _stat(pid)[0]) > 1:
            if _session(pid):
                return self._group(pid)
            came = came or self._homes.get(pid)
        return came

    def _move(self, pids: Iterable[int], group: Path) -> None:
        try:
            if group.name in {GROUP, BEHIND}:
                group.mkdir(exist_ok=True)
                (group / "cpu.idle").write_text("1", encoding="utf-8")
            elif group == self._manager / BUILDS:
                group.mkdir(exist_ok=True)
            if group.name == BEHIND:
                (group / "cpu.max").write_text(MOST, encoding="utf-8")
        except OSError:  # no such class here: then nothing goes there
            return
        if group.name in {GROUP, BEHIND}:
            with contextlib.suppress(OSError):  # the disk is not shared by weight here
                (group / "io.weight").write_text(LAST, encoding="utf-8")
        for pid in pids:
            try:
                self.write(group, pid)
            except OSError:  # it is gone
                continue
