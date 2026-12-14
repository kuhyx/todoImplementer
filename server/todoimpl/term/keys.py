"""Type into a card's session the way kuhy does: a bracketed paste, then Enter.

Mid-turn Claude Code queues the message and takes it at the next tool call, as when he types in the terminal.
"""

from __future__ import annotations

import time

from . import host

BUFFER = "todoimpl-send"
CONFIRM = "Switch model?"  # Claude Code's dialog for a model switch mid-conversation
CONFIRM_WAIT = 3.0


def send(card: str, text: str) -> None:
    """Paste `text` into the card's session and press Enter. Raises RuntimeError when tmux refuses."""
    target = host.pane(card)
    steps = (
        (("load-buffer", "-b", BUFFER, "-"), text),
        (("paste-buffer", "-p", "-d", "-b", BUFFER, "-t", target), None),
        (("send-keys", "-t", target, "Enter"), None),
    )
    for args, stdin in steps:
        done = host.run(*args, stdin=stdin)
        if done.returncode != 0:
            msg = f"tmux {args[0]} failed: {done.stderr.strip()[:300]}"
            raise RuntimeError(msg)


def model(card: str, name: str, *, wait: float | None = None) -> None:
    """Switch the session's model, as `/model <name>` typed in the terminal.

    With history, Claude Code asks "Switch model?" (its first choice is Yes): the pick confirms it with Enter.
    A fresh session switches at once, and no dialog comes within `wait` seconds (default CONFIRM_WAIT).
    """
    send(card, f"/model {name}")
    deadline = time.monotonic() + (CONFIRM_WAIT if wait is None else wait)
    while time.monotonic() < deadline:
        shown = host.run("capture-pane", "-p", "-t", host.pane(card)).stdout
        if CONFIRM in shown:
            host.run("send-keys", "-t", host.pane(card), "Enter")
            return
        time.sleep(0.2)


def escape(card: str) -> None:
    """Press Escape: the running turn stops, as when kuhy presses it."""
    host.run("send-keys", "-t", host.pane(card), "Escape")
