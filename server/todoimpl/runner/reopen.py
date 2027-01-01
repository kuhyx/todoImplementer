"""A message to a card in Done opens it again (kuhy, 2026-12-24, 21b9c44a-0).

The run goes back to stage `term` with `REOPENED` set, and the message resumes its session. Its notes stay
closed in the todo app, so the board shows the card by that mark (`service/closed.py`), the note-done watcher
leaves it (`service/notedone.py`), and Done manually or Cancel only rest the run again (`service/dropping.py`,
`stopping.py`).
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.board.reopened import can
from todoimpl.board.status import REOPENED, TERM_STAGE
from todoimpl.term import doneword

from . import manytrees, reap, worktree
from .files import NeedsYouError, read_json, write_json

if TYPE_CHECKING:
    from .scheduler import Scheduler

_opening = threading.Lock()  # two messages at once: the second waits for the worktree of the first


def back(sched: Scheduler, card: str) -> bool:
    """Put a Done card whose session can resume back at stage `term`; False for any other.

    Never call it under the Scheduler's lock: it may fetch, and it waits for a cleanup that takes that lock.
    """
    from .scheduler import RunnerError  # noqa: PLC0415 - scheduler imports this module

    directory = sched.root / card
    st = store.load(directory)
    if st is None or not can(st):
        return False
    with _opening:
        reap.settle(card)  # Done a moment ago: its cleanup may still remove the worktree
        st = store.load(directory)
        if st is None or not can(st):
            return False
        if st.worktree and not Path(st.worktree).is_dir():  # the cleanup freed it (reap)
            st.worktree = None
            try:
                worktree.attach(st, st.repo, sched.root, body=st.note_body or "")
            except worktree.GitError as exc:
                msg = f"The card's worktree could not be made again: {exc}"
                raise RunnerError(msg, "conflict") from exc
        if many := st.extra.get(manytrees.KEY):  # a task over several repos: the cleanup freed its trees too
            try:
                manytrees.make(many, sched.root, card)
            except NeedsYouError as exc:
                msg = f"The card's worktrees could not be made again: {exc}"
                raise RunnerError(msg, "conflict") from exc
        seen = read_json(directory / "term.json")
        if isinstance(seen, dict) and seen.pop(doneword.KEY, None) is not None:
            write_json(directory / "term.json", seen)  # his "yes we are done" would close it again at once
        st.stage, st.error, st.assignee, st.extra[REOPENED] = TERM_STAGE, None, "claude", True
        with sched._cv:  # noqa: SLF001 - the Scheduler's own lock, as in stopping
            sched.save(card, st)
    return True
