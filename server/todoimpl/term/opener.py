"""Open in terminal: a Terminator window on the card's tmux session, on kuhy's display (DOCS-term.md).

It starts through `systemd-run --user`, never as a child of the board, so a board restart leaves it open. A
Terminator already running takes the window over DBus (it then lives in the GUI session). Closing it, or the GUI
going at the night lockdown, is only a tmux detach.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from pathlib import Path

from . import host

X_SOCKETS = Path("/tmp/.X11-unix")  # noqa: S108 - the X server's fixed socket dir
NO_DISPLAY = "night lockdown: no display"


def display() -> str | None:
    """Return the DISPLAY of kuhy's running X server (`:0` for X0), or None when none runs."""
    try:
        found = sorted(p.name for p in X_SOCKETS.iterdir() if p.name.startswith("X") and p.name[1:].isdigit())
    except OSError:
        return None
    return f":{found[0][1:]}" if found else None


def argv(card: str, shown: str) -> list[str]:
    """Return the command that opens the card's session in a Terminator window on display `shown`."""
    xauth = os.environ.get("XAUTHORITY") or str(Path.home() / ".Xauthority")
    unit = f"todoimpl-open-{host.name(card)}-{uuid.uuid4().hex[:6]}"
    return [
        "systemd-run", "--user", "--quiet", "--collect", f"--unit={unit}",
        f"--setenv=DISPLAY={shown}", f"--setenv=XAUTHORITY={xauth}",
        "terminator", "--title", host.name(card), "-e", host.attach_command(card),
    ]  # fmt: skip


def open_window(card: str) -> None:
    """Open the card's session in a new Terminator window. Raises RuntimeError with the reason it cannot."""
    shown = display()
    if shown is None:
        raise RuntimeError(NO_DISPLAY)
    if not host.exists(card):
        msg = "The card has no terminal session running"
        raise RuntimeError(msg)
    if shutil.which("terminator") is None:
        msg = "terminator is not installed"
        raise RuntimeError(msg)
    done = subprocess.run(argv(card, shown), capture_output=True, text=True, timeout=15, check=False)  # noqa: S603
    if done.returncode != 0:
        msg = f"systemd-run failed: {done.stderr.strip()[:300]}"
        raise RuntimeError(msg)
