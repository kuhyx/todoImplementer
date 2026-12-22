"""A pane whose keyboard is a bare shell's: nothing typed there reaches Claude.

Two ways a live pane gets there. kuhy's `claude` wrapper leaves a `zsh -i` behind once claude ends. And the
context cap's takeover ran the continuation on the pane's terminal while the shell that owns it was stopped;
tmux resumes a stopped pane process at once, so the shell read the keys beside the new claude (21b9c44a-0,
2026-12-22, four sends that never landed: the paste sat in Claude's box, the shell ate the Enter). Send ends
such a pane and resumes the session with the message (`runner/scheduler._send_term`); picks do not type.
"""

from __future__ import annotations

import contextlib
import os
import signal
import time
from pathlib import Path

from . import host

PROC = Path("/proc")
SHELLS = frozenset({"zsh", "bash", "sh", "dash", "fish"})
END_WAIT = 5.0  # seconds the claude on that terminal has to write its transcript's end


def _pane(card: str) -> tuple[int, str] | None:
    """Return the pane's own process and its terminal."""
    done = host.run("display-message", "-p", "-t", host.pane(card), "#{pane_dead} #{pane_pid} #{pane_tty}")
    parts = done.stdout.split()
    if done.returncode != 0 or len(parts) != 3 or parts[0] != "0" or not parts[1].isdigit():  # noqa: PLR2004
        return None
    return int(parts[1]), parts[2]


def _bare(pid: int) -> bool:
    """Say whether `pid` is an interactive shell (no `-c` line) that has its terminal's foreground."""
    try:
        argv = (PROC / str(pid) / "cmdline").read_bytes().decode(errors="replace").split("\0")
        fields = (PROC / str(pid) / "stat").read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()
    except OSError:
        return False
    if Path(argv[0].lstrip("-")).name not in SHELLS:
        return False
    args = [a for a in argv[1:] if a]
    if any(not a.startswith("-") or (not a.startswith("--") and "c" in a) for a in args):
        return False  # a script, or a command line (`zsh -ic claude ...`, how the board starts a session)
    return fields[2] == fields[5] == str(pid)  # process group, the terminal's foreground group


def held(card: str) -> bool:
    """Say whether a bare shell reads the card's pane."""
    pane = _pane(card)
    return pane is not None and _bare(pane[0])


def _others(shell: int, tty: str) -> list[int]:
    """Return the processes that read `tty`, the pane's shell aside (the claude the takeover started there)."""
    found = []
    for entry in PROC.iterdir():
        if not entry.name.isdigit() or int(entry.name) == shell:
            continue
        with contextlib.suppress(OSError):  # gone, or not kuhy's
            if str((entry / "fd" / "0").readlink()) == tty:
                found.append(int(entry.name))
    return found


def clear(card: str) -> bool:
    """End a pane a bare shell reads, and what else runs on its terminal; False: the pane takes prompts."""
    pane = _pane(card)
    if pane is None or not _bare(pane[0]):
        return False
    others = _others(*pane)
    for pid in others:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + END_WAIT
    while time.monotonic() < deadline and any((PROC / str(pid)).exists() for pid in others):
        time.sleep(0.05)
    host.kill(card)
    return True
