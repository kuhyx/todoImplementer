"""What a restart finds in the run root: the cards to drive again, each into its own terminal session."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.board.status import Status, compute
from todoimpl.term import cutover
from todoimpl.term import driver as term_driver
from todoimpl.todo_mcp.model import TodoError

from . import orphans, reparse, retry
from .pipeline import WORK_STAGES

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState
    from todoimpl.board.types import TaskLike


class Notes(Protocol):
    """The todo view: the note behind a card, fresh (the runner's client)."""

    def get_task(self, card: str) -> TaskLike: ...  # noqa: D102


def interrupted(root: Path, notes: Notes) -> list[str]:
    """Return the card ids to queue again: an open card the old pipeline left goes on in its own session.

    The stage pipeline's own recovery (a cut Ship shipping again, a gate run closing, failed runs revived)
    went with the pipeline (plan Step 3): its drive is the card's terminal session now (`term/cutover.py`).
    """
    queue: list[str] = []
    for path in sorted(root.glob("*/state.json")):
        try:
            st = store.load(path.parent)
        except StateError:
            continue
        if st is None:  # pragma: no cover - the file was just globbed
            continue
        reparse.questions(path.parent, st)
        working = st.stage in (*WORK_STAGES, "paused_limit", retry.PAUSED) and (
            st.last_tag not in ("Q", "A") or orphans.read(path.parent) is not None
        )  # a turn still recorded means last_tag is stale: it is running or its result waits
        if working or moves_now(
            root, notes, st
        ):  # the cutover: on in its own terminal session (DOCS-term.md)
            queue.append(st.task_id)
    return queue


RESTING_OPEN = frozenset({Status.NEEDS_YOU, Status.PAUSED_LIMIT, Status.WAITING_PHONE_UPDATE})


def moves_now(root: Path, notes: Notes, st: RunState) -> bool:
    """Say whether an open card the pipeline left resting moves to its terminal session at this start.

    A working or queued one is queued by the rules above anyway; the terminal driver moves it then.
    """
    if not (term_driver.enabled(root, st.task_id) and cutover.moves(st, term_driver.STAGE)):
        return False
    try:
        task = notes.get_task(st.task_id)
    except TodoError:
        return False
    return compute(task, st, live=False, limit_until=None) in RESTING_OPEN
