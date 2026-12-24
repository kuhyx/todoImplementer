"""Close the windows a card's earlier sessions left open after they handed off at the context cap (DOCS-term-reboot.md).

A handoff that cannot start in place opens a new tmux window (`cc_continue_launch.py`, route `tmux`), and the capped
`claude` stays in the old one: the gate refuses each prompt there, so it does nothing more. 2026-12-24: 21 of them
sat in ba5c3ff1-0's session, 1 GB of RAM and 1 GB of swap of the slice all cards share, the day that slice ran full.

A window closes only when each `claude` in it handed off at least `capped.WAIT` ago, is idle, runs no command
(`_works`) and is not the session `term.json` names, and the window is not the one the card shows. Its transcript stays, so
`claude --resume` still opens it. A window with no live `claude` (a dead pane, a shell of his) is left alone.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from todoimpl.sessions import live

from . import capped, host, status

log = logging.getLogger("todoimpl.term")
PROC = Path("/proc")
EVERY = 60.0  # seconds between two looks
FIELDS = "#{window_id} #{window_active} #{window_panes} #{pane_dead} #{pane_pid}"


def _windows(card: str) -> dict[str, int]:
    """Return {window id: pid of its one live pane} of the windows the card does not show."""
    done = host.run("list-panes", "-s", "-t", f"={host.name(card)}", "-F", FIELDS)
    rows = [line.split() for line in done.stdout.splitlines()] if done.returncode == 0 else []
    return {r[0]: int(r[4]) for r in rows if len(r) == 5 and r[1:4] == ["0", "1", "0"]}  # noqa: PLR2004


def _children() -> dict[int, list[int]]:
    """Return {pid: its child pids} of every process."""
    found: dict[int, list[int]] = {}
    for entry in PROC.glob("[0-9]*/stat"):
        try:
            parent = entry.read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()[1]
        except OSError, IndexError:
            continue  # it ended meanwhile
        found.setdefault(int(parent), []).append(int(entry.parent.name))
    return found


def _below(pid: int, children: dict[int, list[int]]) -> set[int]:
    """Return `pid` and every process under it."""
    found, left = set(), [pid]
    while left:
        at = left.pop()
        if at not in found:
            found.add(at)
            left += children.get(at, [])
    return found


def _works(pid: int, children: dict[int, list[int]]) -> bool:
    """Say whether the `claude` at `pid` runs a command.

    Claude Code gives each command, monitor and hook a process session of its own. Its MCP servers share the one of
    `claude` and live as long as it does, so they are no work: on 2026-12-24 each of 23 live sessions had one.
    """
    try:
        own = os.getsid(pid)
    except ProcessLookupError:
        return False
    for child in children.get(pid, []):
        try:
            if os.getsid(child) != own:
                return True
        except ProcessLookupError:
            continue  # it ended meanwhile
    return False


def close(run_dir: Path, card: str, now: float) -> list[str]:
    """Close the card's leftover windows; return the ids of the sessions that ended with them."""
    current = status.read_term(run_dir).get("session_id")
    windows = _windows(card) if current else {}
    if not windows:
        return []
    claudes = {pid: (sid, state) for sid, (pid, state) in live.processes().items()}
    children, ended = _children(), []
    for window, pane in windows.items():
        here = {pid: claudes[pid] for pid in _below(pane, children) if pid in claudes}
        if not here or not all(
            state == "idle" and sid != current and not _works(pid, children) and capped.settled(sid, now=now)
            for pid, (sid, state) in here.items()
        ):
            continue
        if host.run("kill-window", "-t", window).returncode == 0:
            ended += [sid for sid, _ in here.values()]
    if ended:
        log.info("%s: closed the windows of %d sessions that had handed off: %s", card, len(ended), " ".join(ended))
    return ended
