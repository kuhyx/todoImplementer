"""The build lock's ticket queue, the same protocol as buildlock.sh: builds run in arrival order (T2164).

flock alone is not FIFO: on a loaded PC a woken waiter is slow to run and a later arrival takes the lock in
that gap, so one card waited ~20 min behind newer ones. Now each waiter writes
`<root>/build.queue/<12 digits>` (the next number, under `build.queue.lock`) and holds an flock on that
ticket while it waits and while it builds. It goes once fewer than `slots` live tickets are ahead of it (one
slot: it waits on the nearest earlier ticket; more: on that ticket for `RECHECK` s, then it counts again, so
any build that ends lets it on), then takes a free slot lock (buildlock.py, T2419). A ticket whose
flock anyone can take is dead: its owner was killed or the PC rebooted; the next look removes it, so no stale
ticket blocks the queue.
A ticket's line: `<pid> <wait|held> <card> (<cmd>) since <time>`.

Priority first (T2683): a waiter counts as ahead every held ticket and every waiter that goes before it, by
(rank, number). The rank is the card's priority (high 0, medium 1, low 2) from `<root>/<card>/priority` (an
umbrella child's `<root>/<id8>-0/children/<card>/priority`; the board writes it, unknown is medium); a waiter
whose `since` is `AGED` s old ranks as high, so a low card never waits for ever. A held build is never cut.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any

from todoimpl import atomic

from . import flutter_parts
from .cardslice import PARENT

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

QUEUE = "build.queue"
QLOCK = "build.queue.lock"
DIGITS = 12
WIDE = 120  # characters of the command kept in a ticket
PARK = 120.0  # s a card's build that waited its cap (exit 75) keeps its place for the same command (parked)
HOLD = 20.0  # s of them it also counts as ahead (the wrapper's HOLD)
RESERVE = 300.0  # s a dead board check's place is kept for its restarted server (T2168)
RECHECK = 2.0  # s a waiter with more than one slot blocks on one ticket before it counts again (T2420)
POLL = 0.05  # s between tries of a lock with a time limit (fcntl has no timed flock)
BOARD = " board"  # a ticket of the server's own checks (`buildlock.held`) ends with this
GROWS = 25.0  # s after its start in which a build may still grow to its full memory (the wrapper's GROWS)
TESTS = re.compile(r"(^|[ /])flutter (.* )?test( |$)")  # runs as 2 to 4 flutter runs of 2.5 GB each
AGED = 600.0  # s a waiter waits, then ranks as high whatever its priority (T2683; the wrapper's AGED)
LEVEL_FILE = "priority"  # a run dir's one-word priority for the queue (T2683); unknown or missing: medium
LEVELS = {"high": 0, "medium": 1, "low": 2}
CARD_JSON = "priority.json"  # the drive's priority (repotask/files.py, T2533): a turn start copies it over
CHILDREN = "children"
SINCE = "%Y-%m-%d %H:%M:%S"
CARD_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
LINE = re.compile(
    r"(?P<pid>\d+) (?P<state>wait|held|gone|parked) (?P<card>\S+) \((?P<cmd>.*)\) since (?P<at>.+?)"
    r"(?P<board> board)?"
)


@dataclass(frozen=True)
class Ticket:
    """One ticket: number, owner pid, `wait`, `held` or `gone`, card, command, since, board check or not."""

    seq: int
    pid: int
    state: str
    card: str
    command: str
    since: str
    board: bool = False


def tickets(base: Path) -> list[Path]:
    """Return the ticket files under `base`, oldest first (live or not)."""
    queue = base / QUEUE
    found = queue.glob("[0-9]*") if queue.is_dir() else ()
    return sorted(p for p in found if p.name.isdigit())


def _parse(path: Path) -> Ticket:
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        text = ""
    found = LINE.fullmatch(text)
    if found is None:
        return Ticket(int(path.name), 0, "wait", "?", "", "")
    pid, card, cmd = int(found["pid"]), found["card"], found["cmd"]
    return Ticket(int(path.name), pid, found["state"], card, cmd, found["at"], bool(found["board"]))


def _line(state: str, card: str, command: str, since: str = "") -> str:
    since = since or time.strftime(SINCE)
    return f"{os.getpid()} {state} {card} ({command[:WIDE]}) since {since}{BOARD}\n"


def level(base: Path, card: str) -> str:
    """Return a ticket card's priority: its run dir's `priority` (or a child's), else medium."""
    if not CARD_NAME.fullmatch(card):
        return "medium"
    for run in (base / card, base / f"{card.split('-', 1)[0]}-0" / CHILDREN / card):
        try:
            words = (run / LEVEL_FILE).read_text(encoding="utf-8").split()
        except OSError:
            continue
        return words[0] if words and words[0] in LEVELS else "medium"
    return "medium"


def cutoff(now: float | None = None) -> str:
    """Return the `since` at or before which a waiter has waited `AGED` s (same text form: it compares)."""
    return time.strftime(SINCE, time.localtime((time.time() if now is None else now) - AGED))


def rank(base: Path, ticket: Ticket, aged: str) -> int:
    """Return a waiting ticket's rank: 0 high (or waited since `aged` or before), 1 medium, 2 low (T2683)."""
    if ticket.since[:1].isdigit() and ticket.since <= aged:
        return 0
    return LEVELS[level(base, ticket.card)]


def write_level(run: Path, priority: str) -> None:
    """Write a run's priority for the build queue when it changed (drive start, turn start, a pick)."""
    word = priority if priority in LEVELS else "medium"
    path = run / LEVEL_FILE
    try:
        if path.read_text(encoding="utf-8").strip() == word:
            return
    except OSError:
        pass
    with contextlib.suppress(OSError):
        atomic.write_text(path, f"{word}\n", durable=False)


def refresh(run: Path) -> None:
    """At a turn start: copy the drive's priority (a child: its umbrella's) to the run's level file."""
    for source in (run, run.parent.parent) if run.parent.name == CHILDREN else (run,):
        try:
            data = json.loads((source / CARD_JSON).read_text(encoding="utf-8"))
        except OSError, ValueError:
            continue
        if isinstance(data, dict) and data.get("priority") in LEVELS:
            write_level(run, data["priority"])
        return


def _settle(path: Path, fh: IO[bytes]) -> bool:
    """Deal with a dead ticket we hold the lock of: True when it stays as a board check's reserved place.

    The first look stamps it `gone` (its mtime starts the `RESERVE` window); a later look past the window, or
    any dead session ticket, removes it. A file swapped under us (same name, new inode) is left alone.
    """
    found = _parse(path)
    try:
        same = os.fstat(fh.fileno()).st_ino == path.stat().st_ino
    except FileNotFoundError:
        return False
    if same and found.state == "parked":  # a card's call that hit its wait cap: kept for PARK s, then dead
        if time.time() - path.stat().st_mtime < PARK:
            return True
        path.unlink(missing_ok=True)
        return False
    if same and found.board and found.state != "gone":
        path.write_text(
            f"{found.pid} gone {found.card} ({found.command}) since {found.since}{BOARD}\n", encoding="utf-8"
        )
        return True
    if same and found.board and time.time() - path.stat().st_mtime < RESERVE:
        return True
    if same:
        path.unlink(missing_ok=True)
    return False


def listing(base: Path) -> list[Ticket]:
    """Return the live tickets in queue order; a dead one found on the way is settled (`_settle`)."""
    live = []
    for path in tickets(base):
        try:
            fh = path.open("rb")
        except FileNotFoundError:
            continue
        with fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                live.append(_parse(path))
            else:
                _settle(path, fh)
    return live


def lock_within(fh: IO[Any], limit: float | None) -> bool:
    """Take `fh`'s flock, waiting at most `limit` s (None: as long as it takes); say whether we got it."""
    if limit is None:
        fcntl.flock(fh, fcntl.LOCK_EX)
        return True
    end = time.monotonic() + limit
    while True:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if time.monotonic() >= end:
                return False
            time.sleep(POLL)
        else:
            return True


def _live_ahead(mine: Path, passed: set[str]) -> list[Path]:
    """Return the tickets that go before `mine`: waiters by (rank, number), then the held ones (T2683).

    A live held ticket always counts (no build is cut); a live waiter or a parked place counts when it goes
    first. A dead one is settled on the way (a board check's kept place joins `passed`).
    """
    base = mine.parent.parent
    aged = cutoff()
    me = (rank(base, _parse(mine), aged), mine.name)
    waiting: list[tuple[tuple[int, str], Path]] = []
    held: list[Path] = []
    for path in tickets(base):
        if path.name == mine.name or path.name in passed:
            continue
        try:
            fh = path.open("rb")
        except FileNotFoundError:
            continue
        with fh:
            found = _parse(path)
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if found.state == "held":
                    held.append(path)
                    continue
            else:
                if not _settle(path, fh):
                    continue
                if found.state != "parked":  # a board check's place kept for its restarted server
                    passed.add(path.name)
                    continue
                if time.time() - path.stat().st_mtime >= HOLD:  # it may be claimed again
                    continue
            if (key := (rank(base, found, aged), path.name)) < me:
                waiting.append((key, path))
    return [path for _, path in sorted(waiting)] + held


def _short(mine: Path, ahead: list[Path]) -> bool:
    """Say whether memory is too short to start beside the live builds `ahead` (`wait_turn` in the wrapper).

    A waiter ahead and a build younger than `GROWS` have not grown yet, so what they may take is kept free.
    With no live build ahead it is never short: the only build always goes, so nothing starves.
    """
    live = [found for found in map(_parse, ahead) if found.state in {"held", "wait"}]
    if not live:
        return False
    young = time.strftime(SINCE, time.localtime(time.time() - GROWS))
    need = 5000 if TESTS.search(_parse(mine).command) else 3000
    for found in live:
        if found.state == "wait" or found.since > young:
            need += 10000 if TESTS.search(found.command) else 3000
    own = Path("/proc/self/cgroup").read_text(encoding="utf-8").partition("0::")[2]
    manager = own.partition(".service/")[0]  # the user's systemd: a check runs in the slice below it
    return flutter_parts.room(f"{manager}.service/{PARENT}") < need


def _wait(mine: Path, on_wait: Callable[[int], None], slots: int) -> None:
    """Wait until fewer than `slots` tickets go before it; a reserved place is passed over (T2168).

    It blocks on a held ticket when there is one (with one slot until it ends), else on the last waiter ahead
    for `RECHECK` s: ranks change as waiters age or kuhy picks a priority, so it counts again. With a free
    slot it still waits while memory is short (`_short`).
    """
    passed: set[str] = set()
    while len(ahead := _live_ahead(mine, passed)) >= slots or _short(mine, ahead):
        try:
            fh = ahead[-1].open("rb")
        except FileNotFoundError:
            continue
        with fh:
            on_wait(len(ahead))
            if not _live(fh):  # only a parked place is ahead: nothing to block on
                time.sleep(RECHECK / 2)
                continue
            held = _parse(ahead[-1]).state == "held"
            if lock_within(fh, None if slots == 1 and held else RECHECK):
                passed.clear()  # a passed place may have been taken back meanwhile: look again


def _live(fh: IO[bytes]) -> bool:
    """Say whether someone holds `fh`'s ticket (a parked place's flock is free); a lock taken is let go."""
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    fcntl.flock(fh, fcntl.LOCK_UN)
    return False


def _claim(base: Path, card: str, command: str) -> tuple[Path, IO[str]] | None:
    """Take back this check's own dead place (same card and command, a restarted server), if it is kept."""
    for path in tickets(base):
        found = _parse(path)
        if not (found.board and (found.card, found.command) == (card, command[:WIDE])):
            continue
        try:
            fh = path.open("r+", encoding="utf-8")
        except FileNotFoundError:
            continue
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:  # alive: the same check runs in another thread
            fh.close()
            continue
        if found.state == "gone" and time.time() - path.stat().st_mtime >= RESERVE:
            path.unlink()
            fh.close()
            continue
        fh.truncate(0)
        fh.write(_line("wait", card, command, found.since))  # keeps its wait start: aging counts on (T2683)
        fh.flush()
        return path, fh
    return None


@contextlib.contextmanager
def queued(
    base: Path, card: str, command: str, on_wait: Callable[[int], None], slots: int = 1
) -> Iterator[Callable[[], None]]:
    """Take a ticket (or this check's kept place) and wait for its turn; yield a call that marks it held."""
    queue = base / QUEUE
    queue.mkdir(parents=True, exist_ok=True)
    with (base / QLOCK).open("a", encoding="utf-8") as qlock:
        fcntl.flock(qlock, fcntl.LOCK_EX)
        for stale in queue.glob(".new.*"):  # under the queue lock nobody is between create and rename
            stale.unlink(missing_ok=True)
        if (claimed := _claim(base, card, command)) is not None:
            mine, own = claimed
        else:
            mine = queue / f"{max((int(p.name) for p in tickets(base)), default=0) + 1:0{DIGITS}d}"
            fresh = queue / f".new.{os.getpid()}"
            own = fresh.open("w", encoding="utf-8")
            fcntl.flock(own, fcntl.LOCK_EX)
            own.write(_line("wait", card, command))
            own.flush()
            fresh.rename(mine)

    def mark() -> None:
        mine.write_text(_line("held", card, command), encoding="utf-8")  # same inode: the lock stays

    try:
        _wait(mine, on_wait, slots)
        yield mark
    finally:
        mine.unlink(missing_ok=True)
        own.close()
