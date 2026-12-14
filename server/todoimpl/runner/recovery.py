"""What a restart finds in the run root: the runs to queue again, a half-done ship included."""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.board.status import Status, compute
from todoimpl.term import cutover
from todoimpl.term import driver as term_driver
from todoimpl.todo_mcp.model import TodoError
from todoimpl.umbrella import revive

from . import hold, live, orphans, reparse, retry
from .closing import CLOSE_ONLY
from .pipeline import WORK_STAGES
from .restart import resume_ship

if TYPE_CHECKING:
    from todoimpl.board.state import RunState
    from todoimpl.board.types import TaskLike


class Notes(Protocol):
    """The todo view: the note behind a card, fresh (the runner's client)."""

    def get_task(self, card: str) -> TaskLike: ...  # noqa: D102


def interrupted(root: Path, notes: Notes) -> list[str]:
    """Return the card ids to queue again; a run caught mid-ship ships again, at most `MAX_RESUMES` times."""
    queue: list[str] = []
    for path in sorted(root.glob("*/state.json")):
        try:
            st = store.load(path.parent)
        except StateError:
            continue
        if st is None:  # pragma: no cover - the file was just globbed
            continue
        reparse.questions(path.parent, st)
        if moves_now(root, notes, st):  # the cutover: it goes on in its own terminal session (DOCS-term.md)
            queue.append(st.task_id)
        elif st.stage == "shipping":  # Ship is idempotent: it goes on by itself, no click or Needs you (T1988)
            if "umbrella" not in st.extra:  # the umbrella's children count their own resumes
                resume_ship(st, time.time())  # past the cap it waits on the ladder (T2510)
            queue.append(st.task_id)
            store.save(path.parent, st)
        elif (
            st.stage == "gate" and not hold.held()
        ):  # a run that rested here before T2060 ships or closes now
            st.stage, st.error = ("closing", None) if st.closing else ("shipping", None)
            st.extra[CLOSE_ONLY] = st.closing
            store.save(path.parent, st)
            queue.append(st.task_id)
        elif _back_to_work(st, path.parent, notes):
            store.save(path.parent, st)
            queue.append(st.task_id)
        elif st.stage in (*WORK_STAGES, "paused_limit", retry.PAUSED) and (
            st.last_tag not in ("Q", "A") or orphans.read(path.parent) is not None
        ):  # a turn still recorded means last_tag is stale: it is running or its result waits
            queue.append(st.task_id)
    return queue


RESTING_OPEN = frozenset({Status.NEEDS_YOU, Status.PAUSED_LIMIT, Status.WAITING_PHONE_UPDATE})


def moves_now(root: Path, notes: Notes, st: RunState) -> bool:
    """Say whether an open card the pipeline left resting moves to its terminal session at this start.

    A working or queued one is queued by the rules below anyway; the terminal driver moves it then.
    """
    if not (term_driver.enabled(root, st.task_id) and cutover.moves(st, term_driver.STAGE)):
        return False
    try:
        task = notes.get_task(st.task_id)
    except TodoError:
        return False
    return compute(task, st, live=False, limit_until=None) in RESTING_OPEN


def parked(notes: Notes, st: RunState, *, phone: bool = False) -> bool:
    """Say whether the board shows the card in Needs you; done, won't do or an unknown note stay (T2517).

    `phone`: Waiting for phone counts too. The phone watcher passes it: an umbrella whose open children wait only
    for the Pixel shows Waiting for phone (T2687), and live (60efce36-0, 3443110d-0, 2026-12-13) the watcher
    never revived them with the Pixel plugged in.
    """
    try:
        task = notes.get_task(st.task_id)
    except TodoError:  # the todo app is down or the section is gone: look again next start
        return False
    status = compute(task, st, live=False, limit_until=None)
    return status == Status.NEEDS_YOU or (phone and status == Status.WAITING_PHONE_UPDATE)


def umbrella_again(st: RunState, run_dir: Path, now: float) -> bool:
    """Revive a failed umbrella's children the board can take on; back to work when any revived (T2344)."""
    if st.stage != "failed" or "umbrella" not in st.extra or not revive.children(run_dir, now):
        return False
    st.stage, st.error = "implement", None
    st.extra.pop("failed_stage", None)
    return True


def _back_to_work(st: RunState, run_dir: Path, notes: Notes) -> bool:
    """Move a failed run the board can take on itself back to work; True when it did."""
    if st.stage == "live_check" and st.last_tag == "A":  # a live check parked on "the ship" ships (T2684)
        return parked(notes, st) and live.revive_ship_wait(st, run_dir)
    if st.stage != "failed":
        return False
    if "umbrella" in st.extra:  # its children Claude can fix work again (T2344), while kuhy has not closed it
        if parked(notes, st) and umbrella_again(st, run_dir, time.time()):
            return True
    elif (kind := revive.ship_kind(st, run_dir)) is not None and parked(
        notes, st
    ):  # a self-heal text (T2517)
        revive.ship_on(st, kind)
        return True
    if live.rejudgeable(st):  # judged under older rules: judge the stored report again, no turn
        st.stage, st.error, st.last_tag, st.assignee = "live_check", None, None, "claude"
        st.extra.pop("failed_stage", None)
        st.extra["resettle"] = True
        return True
    return False
