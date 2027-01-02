"""Hold ceiling (T2166, T2422): any build-lock holder whose tree does nothing for 2 min gives its slot on.

A holder stuck in pipe_read, futex or sleep (a deadlocked script, a poll loop with nothing to poll) kept every
other card queued for 18-21 min. Every `every` s the server samples the holding ticket's tree (the wrapper and
all below it): CPU ticks, bytes read and written, the set of pids and any process in disk sleep. When nothing
moves for `quiet` s it sends SIGUSR1 to the wrapper, which lets go of the lock and its ticket while the tool
runs on (never killed), and the holder's card hears it as an activity event (its `events.jsonl`). A holder
that uses CPU, does I/O or starts processes is never cut; a trace of either (`TRACE`, `IO_TRACE`) is no work. Skipped: the server's own checks (`buildlock.held`,
the server's pid; they have their own timeouts) and a ticket whose pid is no buildlock.sh.
"""

from __future__ import annotations

import logging
import os
import signal
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from todoimpl.board import state as store

from . import buildlock, buildqueue, buildroom, contention, crowd, heavybuild, heldsave, leftbehind
from .behind import Behind
from .company import Company
from .diskshare import DiskShare
from .halves import Halves

log = logging.getLogger(__name__)
PROC = Path("/proc")
QUIET = 120.0
EVERY = 10.0
SWEEP = 60.0  # s between two searches for browsers that a dead `flutter` left running
TRACE = 0.01  # CPU seconds per second that still count as doing nothing (1 %)
IO_TRACE = 100.0  # bytes per second that do, too: a hung flutter_tester wakes every 120 s and moves 56 (dc295de0)
CPU_FIELDS = slice(11, 15)  # utime stime cutime cstime, after the `)` that closes the command name
TICK = os.sysconf("SC_CLK_TCK")


@dataclass
class _Held:
    """A held build, how it is doing (`contention.Meter`), and whose it is (known only while it runs)."""

    ticket: buildqueue.Ticket
    meter: contention.Meter
    repo: str | None = None
    asked: bool = False  # its card and repo were looked up
    filed: bool = False


@dataclass
class _Seen:
    seq: int
    cpu: float
    io: int
    pids: frozenset[int]
    at: float
    quiet_since: float


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:  # the process is gone
        return ""


def _tree(root: int) -> list[int]:
    found, todo = [], [root]
    while todo:
        pid = todo.pop()
        found.append(pid)
        for task in (PROC / str(pid) / "task").glob("*"):
            todo.extend(int(kid) for kid in _read(task / "children").split())
    return found


def _sample(root: int) -> tuple[float, int, frozenset[int], bool]:
    """Return the tree's CPU seconds, bytes read and written, pids, and whether any is in disk sleep."""
    cpu, io, disk = 0.0, 0, False
    pids = _tree(root)
    for pid in pids:
        fields = _read(PROC / str(pid) / "stat").rpartition(")")[2].split()
        if len(fields) > CPU_FIELDS.stop:
            cpu += sum(int(f) for f in fields[CPU_FIELDS]) / TICK
            disk = disk or fields[0] == "D"
        for line in _read(PROC / str(pid) / "io").splitlines():
            if line.startswith(("rchar:", "wchar:")):
                io += int(line.split()[1])
    return cpu, io, frozenset(pids), disk


def _card(head: buildqueue.Ticket, base: Path) -> str | None:
    """Return the ticket's card, else the run dir its wrapper works in (a `systemd-run` job has no card)."""
    if head.card != "?":
        return head.card
    try:
        rel = (PROC / str(head.pid) / "cwd").readlink().relative_to(base)
    except OSError, ValueError:
        return None
    return rel.parts[0] if rel.parts else None


class Ceiling:
    """Watch the build-lock holder; `tick()` looks once (tests call it), `start()` runs it every `every` s."""

    def __init__(
        self,
        sink: object,
        *,
        quiet: float = QUIET,
        every: float = EVERY,
        halves: Halves | None = None,
        disk: DiskShare | None = None,
        company: Company | None = None,
        behind: Behind | None = None,
    ) -> None:
        """`sink` is the scheduler: its `bus` (when it has one) tells the holder's card.

        `halves` keeps the builds apart on the processor; None leaves them where they are.
        `company` says how many may run at once. `behind` puts what terminal sessions compute behind them.
        """
        self._sink, self.quiet, self._every = sink, quiet, every
        self._halves, self._disk, self._company, self._behind = halves, disk, company, behind
        self._seen: dict[int, _Seen] = {}  # by ticket number: every held slot is watched (T2422)
        self._held: dict[tuple[int, int], _Held] = {}  # by (seq, pid): a seq comes back once the queue empties
        self._saved: bool | None = None  # whether the file of the held builds has any; None: not read yet
        self._sweep = 0.0  # when to look for browsers without their test next
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the daemon thread (idempotent)."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="hold-ceiling", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Stop the thread and wait for it."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(5)

    def _loop(self) -> None:
        due = time.monotonic() + self._every
        while not self._stop.wait(min(self._every, contention.STEP)):
            try:
                if time.monotonic() < due:
                    self.measure()
                    continue
                due = time.monotonic() + self._every
                self.tick()
            except Exception:
                log.exception("hold ceiling tick failed")

    def tick(self) -> None:
        """Sample every holder once; cut one whose tree has been quiet for `quiet` s."""
        base = buildlock.root()
        if (now := time.monotonic()) >= self._sweep:
            self._sweep = now + SWEEP
            # Its busy main thread may never read a request to end, and its profile is of that run only.
            leftbehind.stop(leftbehind.browsers(), grace=0.0, how=signal.SIGKILL)
        held = self.measure()
        live = {t.seq for t in held}
        self._seen = {seq: seen for seq, seen in self._seen.items() if seq in live}
        for head in held:
            self._look(head, base)

    def measure(self) -> list[buildqueue.Ticket]:
        """Look at what each held build uses and waits for; file the heavy ones; return the held tickets."""
        base = buildlock.root()
        queue = buildqueue.listing(base)
        held = [
            t
            for t in queue
            if t.state == "held"
            and t.pid != os.getpid()
            and buildlock.WRAPPER in _read(PROC / str(t.pid) / "cmdline")
        ]
        if self._saved is None:
            self._resume(base, held)
        live = {(t.seq, t.pid) for t in held}
        for key in [key for key in self._held if key not in live]:
            self._ended(self._held.pop(key))
        used = {(t.seq, t.pid): self._weigh(t, base) for t in held}
        if self._behind is not None:  # before the halves: they keep what is behind off the builds' cores
            self._behind.look({pid for pids, _ in used.values() for pid in pids})
        if self._halves is not None:
            # One that fills the PC runs with no other build (`buildroom.whole`): it needs both halves.
            whole = {(t.seq, t.pid) for t in held if buildroom.whole(t)}
            self._halves.look({key: use for key, use in used.items() if key not in whole})
        if self._company is not None:
            ran = {key: one.meter for key, one in self._held.items()}
            self._company.look(queue, {key: cpu for key, (_, cpu) in used.items()}, ran)
        if self._disk is not None:
            self._disk.look({pid for pids, _ in used.values() for pid in pids})
        if self._held or self._saved:
            known = [(b.ticket, b.meter, {"repo": b.repo, "asked": b.asked, "filed": b.filed}) for b in self._held.values()]
            heldsave.save(base, known)
            self._saved = bool(known)
        return held

    def _resume(self, base: Path, held: list[buildqueue.Ticket]) -> None:
        """Go on with what the board before a restart measured; a build that ended meanwhile counts up to there."""
        since = {(t.seq, t.pid): t.since for t in held}
        found = heldsave.load(base)
        self._saved = bool(found)
        for ticket, meter, more in found:
            key, one = (ticket.seq, ticket.pid), _Held(ticket, meter, **more)
            if since.get(key) == ticket.since:
                self._held[key] = one
            else:  # its number and pid may be those of a new build
                self._ended(one)

    def _weigh(self, head: buildqueue.Ticket, base: Path) -> tuple[frozenset[int], float]:
        """File a build that takes over `heavybuild.LIMIT` s by itself, once per ticket; return its pids and CPU s."""
        now = time.time()
        age = heavybuild.held_for(head, now)
        key = (head.seq, head.pid)
        one = self._held.setdefault(key, _Held(head, contention.Meter(now - age)))
        one.ticket = head
        cpu, _, pids, _ = _sample(head.pid)
        meter = one.meter
        # The wrapper's own waits are those of the queue, before it held a slot.
        own = sorted(pids - {head.pid})
        tasks = contention.threads(own)
        meter.look(
            now, cpu, tasks, contention.width(sorted(pids)), contention.waits(own), contention.held_back(own),
            crowd.cores(own),
        )  # fmt: skip
        meter.surroundings(os.getloadavg()[0], contention.periods(head.pid))
        if age < heavybuild.LIMIT:
            return pids, cpu
        if not one.asked:
            one.asked, card = True, _card(head, base)
            if card is not None:
                here = heavybuild.repo_in(PROC / str(head.pid) / "cwd")
                one.repo = here or heavybuild.repo_of(store.run_root(), card)
        if one.repo is not None and not one.filed and meter.alone >= heavybuild.LIMIT:
            one.filed = True
            heavybuild.file(head, one.repo, now, meter)
        return pids, cpu

    def _ended(self, one: _Held) -> None:
        """Log a build that held its slot for over the limit; one that other work slowed down is an overload."""
        meter = one.meter
        if self._company is not None:
            self._company.ended(one.ticket, meter)
        if meter.wall < heavybuild.LIMIT:
            return
        heavybuild.note(store.run_root(), one.ticket, one.repo, meter)
        if one.repo is None or one.filed:
            return
        if heavybuild.own_fault(meter):
            heavybuild.file(one.ticket, one.repo, meter.last, meter)
        else:
            heavybuild.overload(one.ticket, one.repo, meter.last, meter)

    def _look(self, head: buildqueue.Ticket, base: Path) -> None:
        cpu, io, pids, disk = _sample(head.pid)
        now, seen = time.monotonic(), self._seen.get(head.seq)
        moved = seen is None or disk or pids != seen.pids
        gap = 0.1 if seen is None else max(now - seen.at, 0.1)
        if moved or seen is None or cpu - seen.cpu > TRACE * gap or io - seen.io > IO_TRACE * gap:
            self._seen[head.seq] = _Seen(head.seq, cpu, io, pids, now, now)
            return
        seen.cpu, seen.io, seen.at = cpu, io, now
        if now - seen.quiet_since >= self.quiet:
            del self._seen[head.seq]
            self._cut(head, base)

    def _cut(self, head: buildqueue.Ticket, base: Path) -> None:
        try:
            os.kill(head.pid, signal.SIGUSR1)
        except ProcessLookupError:
            return
        log.warning(
            "build lock taken back from %s: no CPU, disk or new process for %g s; "
            "the next build in the queue runs, this one runs on without the lock (ticket %d, pid %d)",
            head.command,
            self.quiet,
            head.seq,
            head.pid,
        )
        card, bus = _card(head, base), getattr(self._sink, "bus", None)
        if card is not None and bus is not None:
            shown = f"reclaimed: {head.command}, {self.quiet:g} s"
            bus.publish(
                card, {"type": "activity", "at": time.time(), "kind": "system", "text": shown, "tool": None}
            )
