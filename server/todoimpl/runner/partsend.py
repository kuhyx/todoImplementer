"""New parts of a repo card go into its terminal session (DOCS-term.md, "New parts").

Methods of the Scheduler: `send_parts` is what Start does, `send_new` what the loop of `repotask/autosend.py`
asks for a note written in the todo app, and `send_now` what a form of the board does (`http/newtask.py`).
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.errors.marks import own
from todoimpl.repotask import quiet
from todoimpl.term import driver as term_driver
from todoimpl.term import inputbox
from todoimpl.term import parts as term_parts
from todoimpl.term.watch import KEY

if TYPE_CHECKING:
    from collections.abc import Callable

    from todoimpl.board.state import RunState
    from todoimpl.repotask.model import Part
    from todoimpl.service.cards import CardTask
    from todoimpl.todo_mcp.items import Item

    from .scheduler import Scheduler

# At work, or its turn ended. Not at a dialog, on the plan limit, lost, or ended (kuhy quit it: Start resumes it).
TAKES = frozenset({"working", "finished", "needs"})
QUIT = "ended"  # kuhy quit it; a form of the board resumes it, a note he types in the todo app does not
SENDING = threading.Lock()  # two that find the same new part at once would both type it
log = logging.getLogger("todoimpl.runner.partsend")


def send_parts(sched: Scheduler, card: str, st: RunState, item: Item, new: list[Part]) -> None:
    """Type the parts the session never saw into it, then record that it has them."""
    unsent = {part.key for part in term_parts.unseen(st, item, sched.root / card)} - {
        part.key for part in new
    }
    sched._send_term(card, st, term_parts.text(new, sched.root / card))  # noqa: SLF001
    with sched._cv:  # noqa: SLF001 - the Scheduler's own lock
        if (now := store.load(sched.root / card)) is not None:
            term_parts.give(now, sched.root / card, item, unsent)
            sched.save(card, now)


def _new(sched: Scheduler, card: str, item: Item) -> tuple[RunState, list[Part]] | None:
    """Return the run and the parts its terminal session was never given; None when none runs or it is busy.

    An error ticket is not among them: the errors loop starts those, behind its usage gate (`errors/gate.py`).
    """
    with sched._cv:  # noqa: SLF001
        st = store.load(sched.root / card)
        if st is None or st.stage != term_driver.STAGE or sched.busy(card):
            return None
        unseen = term_parts.unseen(st, item, sched.root / card)
        if term_parts.TEXTS not in st.extra:  # a session from before the texts were kept
            term_parts.give(st, sched.root / card, item, {part.key for part in unseen})
            sched.save(card, st)
        return st, [part for part in unseen if not own(part.body)]


def _kind(st: RunState) -> str | None:
    return (st.extra.get(KEY) or {}).get("kind")


def _ready(
    sched: Scheduler, card: str, item: Item, quiet: Callable[[Part], bool]
) -> tuple[RunState, list[Part]] | None:
    """Return the run and its quiet new parts when there are some and its session is one that takes typing."""
    if (found := _new(sched, card, item)) is None:
        return None
    st, new = found
    still = [part for part in new if quiet(part)]  # asks for each part: its quiet time starts now
    return (st, still) if still and _kind(st) in TAKES else None


def send_new(sched: Scheduler, task: CardTask, quiet: Callable[[Part], bool]) -> list[str]:
    """Send the card's new parts that are `quiet` into its running session; return the keys sent.

    `task` is the board's copy, seconds old. The note is read again only when there is something to send.
    """
    card = task.id
    if _ready(sched, card, task.item, quiet) is None or not inputbox.ready(card):
        return []
    with SENDING:
        item = sched.client.get_task(card).item
        if (found := _ready(sched, card, item, quiet)) is None:
            return []
        send_parts(sched, card, found[0], item, found[1])
    return [part.key for part in found[1]]


def send_now(sched: Scheduler, card: str, title: str = "") -> bool | None:
    """Send the part `title` a form of the board just wrote (without a title all new ones); say if it went.

    None when the card has no terminal session: Start is what it needs. A session that has quit resumes
    with the part. One that takes no typing now (a dialog, a draft of his, the plan limit) gets it from the loop of
    `repotask/autosend.py` as soon as it does.
    """
    from .scheduler import RunnerError  # noqa: PLC0415 - scheduler imports this module

    st = store.load(sched.root / card)
    if st is None or st.stage != term_driver.STAGE:
        return None
    with SENDING:
        item = sched.client.get_task(card).item
        found = _new(sched, card, item)  # None: a click of the card is on its way
        st, new = found or (st, term_parts.unseen(st, item, sched.root / card))
        if not (mine := [part for part in new if title in ("", part.title)]):
            return True  # the loop, or a second form, gave it a moment ago
        takes = found and (_kind(st) == QUIT or (_kind(st) in TAKES and inputbox.ready(card)))
        try:
            if takes:
                send_parts(sched, card, st, item, mine)
                return True
        except RunnerError as exc:
            log.warning("the new part of %s did not reach its session (%s)", card, exc)
        quiet.press(sched.root, card, [term_parts.digest(part) for part in mine])
        return False
