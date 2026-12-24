"""One ticket of the build queue (buildqueue.py): its file, its one line of text and what the line says."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

QUEUE = "build.queue"
WIDE = 120  # characters of the command kept in a ticket
BOARD = " board"  # a ticket of the server's own checks (`buildlock.held`) ends with this
SINCE = "%Y-%m-%d %H:%M:%S"
LINE = re.compile(
    r"(?P<pid>\d+) (?P<state>wait|held|gone|parked) (?P<card>\S+) \((?P<cmd>.*)\) since (?P<at>.+?)"
    r"(?P<board> board)?"
)


@dataclass(frozen=True)
class Ticket:
    """One ticket: number, owner pid, `wait`, `held`, `gone` or `parked`, card, command, since, board."""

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


def parse(path: Path) -> Ticket:
    """Read a ticket file; one that is gone or says nothing we know is a nameless waiter."""
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        text = ""
    found = LINE.fullmatch(text)
    if found is None:
        return Ticket(int(path.name), 0, "wait", "?", "", "")
    pid, card, cmd = int(found["pid"]), found["card"], found["cmd"]
    return Ticket(int(path.name), pid, found["state"], card, cmd, found["at"], bool(found["board"]))


def line(state: str, card: str, command: str, since: str = "") -> str:
    """Return the line of a board check's ticket, waiting since `since` (now when none is given)."""
    since = since or time.strftime(SINCE)
    return f"{os.getpid()} {state} {card} ({command[:WIDE]}) since {since}{BOARD}\n"
