"""Where a live claude runs: in the board's own tmux (`tmux -L todoimpl`), or in which terminal of kuhy's.

The answer comes from `/proc` alone: the claude's parent chain. A chain through a pane of the board's tmux
is a board-hosted session (its tmux session name says which); else the first known terminal program in the
chain names the terminal ("Terminator", "ssh", ...). No model, no network, a few small reads per claude.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from todoimpl.term import host

# comm (as /proc/<pid>/stat cuts it to 15 characters) -> the name the board shows
TERMINALS = {
    "terminator": "Terminator",
    "gnome-terminal-": "GNOME Terminal",
    "kitty": "kitty",
    "alacritty": "Alacritty",
    "konsole": "Konsole",
    "xterm": "xterm",
    "code": "VS Code",
    "sshd": "ssh",
    "tmux: server": "tmux",
    "screen": "screen",
}
OTHER = "a terminal"
OWN = "s-"  # host key of kuhy's own sessions, `s-<id8>`; a task card's is `<note8>-<n>`
DEPTH = 40  # parent steps walked at most (a cycle or a deep tree ends the walk)


@dataclass(frozen=True, slots=True)
class Place:
    """Where one claude runs: `tmux` is its board tmux session name, else `terminal` names kuhy's terminal."""

    terminal: str
    tmux: str | None = None

    @property
    def card(self) -> str | None:
        """Return the host key of a board-hosted session (`host.name(key)` is its tmux name), else None."""
        return self.tmux.removeprefix(host.PREFIX) if self.tmux is not None else None


def _stat(pid: int, proc: Path) -> tuple[str, int] | None:
    """Return (comm, ppid) of a pid, None when it is gone."""
    try:
        raw = (proc / str(pid) / "stat").read_text(encoding="utf-8")
    except OSError:
        return None
    comm = raw[raw.find("(") + 1 : raw.rfind(")")]
    fields = raw[raw.rfind(")") + 2 :].split()
    try:
        return comm, int(fields[1])
    except IndexError, ValueError:
        return None


def panes() -> dict[int, str]:
    """Return {pane pid: tmux session name} of every pane on the board's tmux socket ({} when none runs)."""
    try:
        done = host.run("list-panes", "-a", "-F", "#{pane_pid} #{session_name}")
    except OSError:
        return {}
    found: dict[int, str] = {}
    if done.returncode != 0:
        return found
    for line in done.stdout.splitlines():
        pid, _, name = line.partition(" ")
        if pid.isdigit() and name:
            found[int(pid)] = name
    return found


def of(pid: int, tmux_panes: dict[int, str], proc: Path | None = None) -> Place:
    """Return where the claude at `pid` runs, from its parent chain."""
    proc = proc or Path("/proc")
    seen: set[int] = set()
    current = pid
    for _ in range(DEPTH):
        if current in tmux_panes:
            return Place("tmux", tmux_panes[current])
        found = _stat(current, proc)
        if found is None or current in seen or current <= 1:
            break
        seen.add(current)
        comm, parent = found
        if current != pid and comm in TERMINALS:
            return Place(TERMINALS[comm])
        current = parent
    return Place(OTHER)
