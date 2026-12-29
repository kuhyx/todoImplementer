"""Claude Code's permission prompt in a card's pane: what it asks, and kuhy's Allow or Deny from the board (DOCS-term-asking.md).

Claude Code asks before a removal it cannot rule out, in bypass mode too, and refuses by itself after 2 minutes.
2ed6252f-0, 2026-12-24: the card said "Claude needs your permission" with no way to answer, and his message only
waited behind the prompt (kuhy: "shows no way ofacutally granitng them"). Seen on 2.1.358: a paste with Enter
never answers it, it queues the message and starts the 2 minutes again; a choice's digit answers at once.

A shell's own `[Y/n]` before claude starts is answered the same way (a5f05d17-0, 2026-12-25: oh-my-zsh's update).
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass

from . import host

QUESTION = re.compile(r"^\s*Do you want\b.*\?\s*$")
CHOICE = re.compile(r"^\s*(?:❯\s*)?(\d)\.\s+(\S.*?)\s*$")
PICKED = re.compile(r"^\s*❯\s*\d\.\s+\S")
QUOTED = re.compile(r"^\s*│ ?(.*?)\s*$")
SHELL = re.compile(r"\[[Yy]/[Nn]\]\s*[:?]?\s*$")  # the pane's last line: a shell waits for y or n
RULE = re.compile(r"^─{20,}")  # the prompt's top edge: at the first column, as a line of the command never is
DOTS = re.compile(r"^\s*╌{20,}\s*$")  # the lines around what a prompt with no `│` would run
BASH = "Bash command"
AFTER = 8  # lines under the question: the choices and the key hints
GONE = "that prompt is gone: it was answered or timed out, or Claude asks for something else now"
GONE_WAIT = 3.0


@dataclass(frozen=True)
class Asking:
    """One prompt: what it wants to run (a shell's: its question), why it asks, and the keys that answer it."""

    command: str
    reason: str
    allow: str
    deny: str

    @property
    def id(self) -> str:
        """Name this command, however wide the pane wraps it: a late tap must never allow another one."""
        return hashlib.sha256("".join(self.command.split()).encode()).hexdigest()[:16]


def read(screen: str) -> Asking | None:
    """Return the prompt the pane shows, None without one."""
    lines = [ln for ln in screen.splitlines() if ln.strip()]
    if (asked := shell(screen)) is not None:
        return asked
    at = next((i for i in range(len(lines) - 1, -1, -1) if QUESTION.match(lines[i])), None)
    if at is None or len(lines) - at - 1 > AFTER:
        return None  # none, or words further up in the chat
    picks = [m.groups() for ln in lines[at + 1 :] if (m := CHOICE.match(ln))]
    allow = next((digit for digit, label in picks if label == "Yes"), None)
    deny = next((digit for digit, label in picks if label.startswith("No")), None)
    if allow is None or deny is None:
        return None
    top = next((i for i in range(at - 1, -1, -1) if RULE.match(lines[i])), -1)
    asked = lines[top + 1 : at]
    said = _plain(asked) or _quoted(asked) or ["\n".join(ln.strip() for ln in asked if not DOTS.match(ln))]
    command = said[0]
    if top < 0:
        command = f"…\n{command}"  # taller than the pane: he must see that its start is missing
    return Asking(command, " ".join(said[1].split()) if len(said) > 1 else "", allow, deny)


def _quoted(lines: list[str]) -> list[str]:
    """Return each run of lines with a bar before them: the command, then why it asks."""
    blocks: list[list[str]] = [[]]
    for line in lines:
        if found := QUOTED.match(line):
            blocks[-1].append(found[1])
        elif blocks[-1]:
            blocks.append([])
    return ["\n".join(b) for b in blocks if b]


def _plain(lines: list[str]) -> list[str]:
    """Return [command, reason] of a Bash prompt that quotes nothing, as in default mode (seen 2026-12-29); else [].

    It names itself, says what it does, then has the command between two dotted lines. A bar before only some
    of those is the command's own: reading just them would hide the rest of what Allow runs.
    """
    dots = [i for i, ln in enumerate(lines) if DOTS.match(ln)]
    text = [ln.strip() for ln in lines]
    if len(dots) > 1 and text[0] == BASH and not all(QUOTED.match(ln) for ln in lines[dots[0] + 1 : dots[-1]]):
        return ["\n".join(text[dots[0] + 1 : dots[-1]]), "\n".join(text[1 : dots[0]] + text[dots[-1] + 1 :])]
    return []


def shown(card: str) -> dict[str, str] | None:
    """Return the prompt in the pane of one of his own sessions, as its row carries it; None without one."""
    found = read(host.screen(card))
    return {"id": found.id, "command": found.command, "reason": found.reason} if found is not None else None


def shell(screen: str) -> Asking | None:
    """Return the yes or no a shell waits for on the pane's last line, None without one."""
    last = next((ln.strip() for ln in reversed(screen.splitlines()) if ln.strip()), "")
    return Asking(last, "", "y", "n") if SHELL.search(last) else None


def other(screen: str) -> bool:
    """Say whether the pane waits at a choice `read` does not know (no plain Yes and No): only the terminal answers it."""
    tail = [ln for ln in screen.splitlines() if ln.strip()][-AFTER:]
    return any(PICKED.match(ln) for ln in tail)


def answer(card: str, ask: str, *, allow: bool) -> None:
    """Press Yes or No at the prompt `ask`; RuntimeError when the pane no longer shows that one."""
    found = read(host.screen(card)) if host.alive(card) else None
    if found is None or found.id != ask:
        raise RuntimeError(GONE)
    _press(card, found.allow if allow else found.deny)


def dismiss(card: str) -> None:
    """Press No at a prompt that is up: a message he just sent waits behind it."""
    if (found := read(host.screen(card))) is not None:
        _press(card, found.deny)


def _press(card: str, key: str) -> None:
    done = host.run("send-keys", "-t", host.pane(card), key)
    if done.returncode != 0:
        msg = f"tmux send-keys failed: {done.stderr.strip()[:300]}"
        raise RuntimeError(msg)
    deadline = time.monotonic() + GONE_WAIT  # the card's next reading must not find it again
    while read(host.screen(card)) is not None and time.monotonic() < deadline:
        time.sleep(0.1)
