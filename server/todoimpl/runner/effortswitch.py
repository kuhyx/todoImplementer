"""kuhy pins a card's reasoning effort from the drawer's effort picker (b5c887e4-0), as modelswitch pins a model.

- A card that has not started (Backlog, Cancelled, a repo card between cycles) only saves the pick
  (`effortpick.FILE`, or the resting run's pin); its next Start runs at it.
- A terminal card keeps the pin, and its live session switches at once: `/effort <level>` typed into it
  (`term/keys.effort`; the credit REPL reopens its SDK client at the level). An ended one starts at it.
- `default` drops the pin: a live session goes back to kuhy's temporary default (`runoverride`), else to the
  level his settings give its model.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl import effortpick, runoverride
from todoimpl.board import state as store
from todoimpl.term import driver as term_driver
from todoimpl.term import host as term_host
from todoimpl.term import keys as term_keys
from todoimpl.term import runon as term_runon
from todoimpl.term import shellpane as term_shellpane
from todoimpl.term import status as term_status

from . import prepin
from .modelswitch import NO_PICK

if TYPE_CHECKING:
    from .scheduler import Scheduler


def pick(sched: Scheduler, card: str, level: str) -> None:
    """Pin `card` to `level` (an id of `effortpick.IDS`); a live terminal session switches to it."""
    from .scheduler import RunnerError  # noqa: PLC0415 - scheduler imports this module

    if level not in effortpick.IDS:
        msg = f"unknown effort {level}"
        raise RunnerError(msg, "bad_request")
    directory = sched.root / card
    if prepin.resting(store.load(directory)):
        prepin.check(sched, card)  # the note's read stays outside the lock, as in modelswitch.pick
    with sched._cv:  # noqa: SLF001 - the Scheduler's own lock, as in modelswitch.pick
        st = store.load(directory)
        if prepin.resting(st) and not sched.busy(card):
            if st is None:
                effortpick.save(directory, level)
            else:
                effortpick.pin(st, level)
                sched.save(card, st)
            return
        st = sched._load(card)  # noqa: SLF001
        if st.stage in NO_PICK:
            msg = f"The run is {st.stage}: no turn to switch"
            raise RunnerError(msg, "disabled")
        effortpick.pin(st, level)
        sched.save(card, st)
        live = st.stage == term_driver.STAGE and term_host.alive(card) and bool(term_status.read_term(directory))
        live = live and not term_shellpane.held(card)  # a bare shell would run it: the next Send resumes on the pin
        model, effort = runoverride.runs_on(st)
    if live:  # a session before its first hook starts at the pin when it next starts
        try:
            term_keys.effort(card, term_runon.effort_word(directory, model, effort))
            term_runon.note(directory, term_runon.given(st, directory)[0], effort)
        except RuntimeError as exc:
            raise RunnerError(str(exc), "conflict") from exc
