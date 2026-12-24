"""How a message kuhy sends reaches a card's session: typed into its pane, or as the prompt that resumes it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import capped, driver, host, keys, runon, shellpane, status

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState


def deliver(st: RunState, run_dir: Path, card: str, text: str) -> None:
    """Paste `text` into the live session, or resume with it one that takes no typing.

    A live session first follows kuhy's temporary default (`runon`); a resumed one starts on it.
    Raises RuntimeError when tmux refuses or no session exists.
    """
    sid = status.read_term(run_dir).get("session_id")
    if sid:  # its claude ended, or runs beside a shell that eats the keys: resume, never type (21b9c44a-0)
        shellpane.clear(card)
    if host.alive(card) and (not sid or capped.handoff(str(sid)) is None):
        runon.follow(st, run_dir, card)
        keys.send(card, text)
    elif sid:  # ended, or capped: its pane takes no prompt and a fresh session continues it
        if host.alive(card):
            host.kill(card)
        driver.resume(st, run_dir, str(sid), text)
    else:
        msg = f"{card} has no session to resume yet"
        raise RuntimeError(msg)
