"""New parts of a repo card go into its terminal session (DOCS-term.md, "New parts").

Both are methods of the Scheduler: `send_parts` is what Start does, `send_new` what the loop of
`repotask/autosend.py` asks for a note written in the todo app, which presses no Start.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.errors.marks import own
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


def send_parts(sched: Scheduler, card: str, st: RunState, item: Item, new: list[Part]) -> None:
    """Type the parts the session never saw into it, then record that it has them."""
    unsent = {part.key for part in term_parts.unseen(st, item, sched.root / card)} - {part.key for part in new}
    sched._send_term(card, st, term_parts.text(new, sched.root / card))  # noqa: SLF001
    with sched._cv:  # noqa: SLF001 - the Scheduler's own lock
        if (now := store.load(sched.root / card)) is not None:
            term_parts.give(now, sched.root / card, item, unsent)
            sched.save(card, now)


def _ready(
    sched: Scheduler, card: str, item: Item, quiet: Callable[[Part], bool]
) -> tuple[RunState, list[Part]] | None:
    """Return the run and its new parts when all are quiet and its session is one that takes typing.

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
        new = [part for part in unseen if not own(part.body)]
    still = [quiet(part) for part in new]  # a list: each part's quiet time starts now
    takes = (st.extra.get(KEY) or {}).get("kind") in TAKES
    return (st, new) if new and all(still) and takes else None


def send_new(sched: Scheduler, task: CardTask, quiet: Callable[[Part], bool]) -> list[str]:
    """Send the card's new parts into its running session once all are `quiet`; return the keys sent.

    `task` is the board's copy, seconds old. The note is read again only when there is something to send.
    """
    card = task.id
    if _ready(sched, card, task.item, quiet) is None or not inputbox.ready(card):
        return []
    item = sched.client.get_task(card).item
    if (found := _ready(sched, card, item, quiet)) is None:
        return []
    send_parts(sched, card, found[0], item, found[1])
    return [part.key for part in found[1]]
