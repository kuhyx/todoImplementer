"""How a message kuhy sends reaches a card's session: typed into its pane, or as the prompt that resumes it.

A session the context cap ended takes neither while its continuation is on the way, nor does one the board just
brought back after a kill until its input box is up: the message is held and the watch gives it to the new
session (`held.py`).
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from . import asking, capped, driver, held, host, keys, revive, runon, shellpane, status

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState


# The shell would eat the message: one kuhy sent never reached claude (a5f05d17-0, 2026-12-25).
SHELL_ASKS = "its terminal asks a yes or no first: tap Allow or Deny, then send again"


def deliver(st: RunState, run_dir: Path, card: str, text: str) -> None:
    """Paste `text` into the live session, or resume with it one that takes no typing.

    Raises RuntimeError when tmux refuses, no session exists or a shell's question is up.
    """
    if asking.shell(host.screen(card)) is not None:
        raise RuntimeError(SHELL_ASKS)
    with held.LOCK:
        pending = capped.pending(status.read_term(run_dir).get("session_id"))
        if pending or held.texts(run_dir) or revive.starting(run_dir, card, time.time()):
            held.add(run_dir, text)  # after one that waits already, so they arrive in his order
            return
        if not host.alive(card):  # under the lock: the watch may bring a killed session back right now
            _now(st, run_dir, card, text)
            return
    _now(st, run_dir, card, text)


def flush(st: RunState, run_dir: Path, card: str, now: float) -> bool:
    """Give the held messages to the session that continues the card once it takes them; True when given."""
    if not held.texts(run_dir) or not held.due(run_dir, card, now):
        return False
    with held.LOCK:
        _now(st, run_dir, card, "\n\n".join(held.texts(run_dir)))
        held.clear(run_dir)  # after the send: a crash between repeats a message, never loses one
    return True


def _now(st: RunState, run_dir: Path, card: str, text: str) -> None:
    """Send `text`; a live session first follows his temporary default (`runon`), a resumed one starts so."""
    sid = status.read_term(run_dir).get("session_id")
    if sid:  # its claude ended, or runs beside a shell that eats the keys: resume, never type (21b9c44a-0)
        shellpane.clear(card)
    if host.alive(card) and (not sid or capped.handoff(str(sid)) is None):
        runon.follow(st, run_dir, card)
        keys.send(card, text)
        asking.dismiss(card)  # else it waits behind the prompt, whose 2 minutes it just started again
    elif sid:  # ended, or capped and never continued: a fresh session does, from the handoff
        if host.alive(card):
            host.kill(card)
        driver.resume(st, run_dir, str(sid), text)
    else:
        msg = f"{card} has no session to resume yet"
        raise RuntimeError(msg)
