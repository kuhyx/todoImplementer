"""Send into a claude that runs in kuhy's own terminal: the board takes it over into its tmux first.

kuhy (2026-12-19): "i dont care that session started or is running in terminator on pc, todo implementer from
phone should be able to access it and send stuff to it". The board cannot type into a terminal it does not own:
the kernel's legacy TIOCSTI is off and ptrace is scoped. So Send ends that claude with SIGTERM, as the context
gate's in-place handoff does, and resumes it in the board's tmux (`ti-s-<id8>`) with the text as its next
prompt: `claude --resume <id> --model <its model> <text>` through his wrapper, like a claude that quit
(`termsession.send`). From then on the board hosts it: later sends are pastes, Open shows it, and it comes back
after a reboot.

- Only a claude that does nothing now is ended: its session file says `idle`, and nothing runs under it but its
  MCP servers (no Bash tool shell, no background command, no agent watcher of a running subagent). A working one
  is refused with a reason, and the send can go once it stops.
- The old terminal gets one line naming where the session went (written to its tty, never typed into it).
- A new Terminator window shows the session on his display, as Open does, so the PC view goes on.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

from todoimpl.term import host, keys, opener

from . import live

if TYPE_CHECKING:
    from collections.abc import Callable

log = logging.getLogger("todoimpl.sessions")

LOCK = threading.Lock()
SESSION_PREFIX: Final = "s-"  # host key `s-<id8>`, as termsession.key
STOP_WAIT: Final = 15.0  # seconds a claude gets to exit after SIGTERM (its SessionEnd hooks run first)
POLL: Final = 0.1
SHELLS: Final = frozenset({"zsh", "bash", "sh", "dash", "fish"})  # a Bash tool call or a background command
WATCHERS: Final = ("agent_watchdog",)  # a hook watching a subagent or background shell that still runs
NO_SHOW: Final = frozenset({"ssh"})  # a terminal on another machine: no window on the PC's display


@dataclass(frozen=True, slots=True)
class Proc:
    """The /proc and session-file reads the takeover needs, so tests can give their own."""

    root: Path = Path("/proc")
    sessions: Callable[[], Path] = live.sessions_dir

    def status(self, pid: int) -> str | None:
        """Return Claude Code's own status of the claude at `pid` (`idle`, `busy`, `waiting`, `shell`), None when unknown."""
        try:
            data = json.loads((self.sessions() / f"{pid}.json").read_text(encoding="utf-8"))
        except OSError, ValueError:
            return None
        found = data.get("status") if isinstance(data, dict) else None
        return found if isinstance(found, str) else None

    def children(self, pid: int) -> list[int]:
        """Return the pids of every child of `pid` (each thread's children)."""
        found: list[int] = []
        try:
            tasks = list((self.root / str(pid) / "task").iterdir())
        except OSError:
            return found
        for task in tasks:
            try:
                found += [
                    int(c) for c in (task / "children").read_text(encoding="utf-8").split() if c.isdigit()
                ]
            except OSError:
                continue
        return found

    def args(self, pid: int) -> list[str]:
        """Return the argv of `pid`, [] when it is gone."""
        try:
            raw = (self.root / str(pid) / "cmdline").read_bytes()
        except OSError:
            return []
        return [a.decode(errors="replace") for a in raw.split(b"\0") if a]

    def alive(self, pid: int) -> bool:
        """Say whether `pid` still runs (a zombie counts as gone)."""
        try:
            raw = (self.root / str(pid) / "stat").read_text(encoding="utf-8")
        except OSError:
            return False
        return raw[raw.rfind(")") + 2 :][:1] not in {"Z", "X", ""}

    def tty(self, pid: int) -> str | None:
        """Return the terminal the claude reads from (`/dev/pts/<n>`), None when it reads no terminal."""
        try:
            found = os.readlink(self.root / str(pid) / "fd" / "0")
        except OSError:
            return None
        return found if found.startswith("/dev/pts/") else None


PROC = Proc()


def key(session_id: str) -> str:
    """Return the host key the taken-over session gets: `s-<id8>` (tmux `ti-s-<id8>`)."""
    return f"{SESSION_PREFIX}{session_id[:8]}"


def _working(pid: int, proc: Proc) -> bool:
    """Say whether something runs under the claude: a shell (a tool call, a background job) or a watcher."""
    for child in proc.children(pid):
        args = proc.args(child)
        if not args:
            continue
        if Path(args[0]).name in SHELLS or any(w in a for a in args for w in WATCHERS):
            return True
    return False


def blocker(pid: int | None, terminal: str, proc: Proc | None = None) -> str | None:
    """Return why the claude at `pid` in his `terminal` cannot be taken over now, None when it can."""
    proc = proc or PROC
    if pid is None:
        return f"it runs in {terminal} on the PC: type there"
    status = proc.status(pid)
    if status == "waiting":
        return f"Claude waits at a question in {terminal} on the PC: answer it there"
    if status != "idle" or _working(pid, proc):
        return f"Claude is working in {terminal} on the PC: Send takes it over once it stops"
    return None


def model_of(args: list[str]) -> str | None:
    """Return the `--model` the claude was started with, None when it named none."""
    for i, arg in enumerate(args):
        if arg == "--model" and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith("--model="):
            return arg.split("=", 1)[1]
    return None


def stop(pid: int, proc: Proc, wait: float = STOP_WAIT) -> bool:
    """SIGTERM the claude and wait for it to exit; True once it has."""
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if not proc.alive(pid):
            return True
        time.sleep(POLL)
    return not proc.alive(pid)


def tell(tty: str | None, card: str) -> None:
    """Write one line to the old terminal naming where the session went (output, never typed input)."""
    if tty is None:
        return
    line = f"\r\ntodoImplementer took this session over (Send from the phone). It runs on in: {host.attach_command(card)}\r\n"
    try:
        fd = os.open(tty, os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
    except OSError:
        return
    try:
        os.write(fd, line.encode())
    except OSError:
        pass
    finally:
        os.close(fd)


def show(card: str, terminal: str) -> None:
    """Open the session in a Terminator window on his display, as Open does; never fails the send."""
    if terminal in NO_SHOW or opener.display() is None:
        return
    try:
        opener.open_window(card)
    except (RuntimeError, OSError) as exc:
        log.warning("takeover: no window for %s: %s", card, exc)


def move(session_id: str, cwd: str, pid: int, terminal: str, text: str, proc: Proc | None = None) -> str:
    """End the claude in his terminal and resume it with `text` in `ti-s-<id8>`; return what happened.

    Raises RuntimeError with the reason when it cannot (it works again, it does not stop, tmux refuses).
    """
    proc = proc or PROC
    card = key(session_id)
    with LOCK:
        if host.alive(card):  # another send took it over a moment ago: type into it
            keys.send(card, text)
            return "Sent."
        if (why := blocker(pid, terminal, proc)) is not None:
            raise RuntimeError(why)
        args, tty = proc.args(pid), proc.tty(pid)
        if not stop(pid, proc):
            msg = f"Claude in {terminal} did not stop: type there"
            raise RuntimeError(msg)
        host.start(
            card, Path(cwd), None, host.claude_line(None, model=model_of(args), resume=session_id, text=text)
        )
    tell(tty, card)
    show(card, terminal)
    return f"Moved from {terminal} to {host.name(card)} and sent."
