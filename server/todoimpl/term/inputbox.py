"""Whether a session's input box is empty, so a paste and Enter from the board is its own message.

A draft of kuhy's would go out with the paste, and a dialog (a permission, a question, "trust this folder?")
would take the Enter as its answer. Both put text after the prompt sign. Claude Code's own grey words in an
empty box (a suggestion, "Press up to edit queued messages") are drawn dim and do not count.
"""

from __future__ import annotations

import re

from . import host

SIGN = "❯"
_DIM = re.compile(r"\x1b\[2m.*?(?:\x1b\[(?:0|22)?m|$)")
_ANSI = re.compile(r"\x1b\[[0-9;:?]*[A-Za-z]")
_RULE = frozenset("─━")


def draft(screen: str) -> str | None:
    """Return the words in the input box the pane (read with its colours) ends in, None without a box."""
    lines = [_ANSI.sub("", _DIM.sub("", line)).strip() for line in screen.splitlines()]
    at = next((i for i in range(len(lines) - 1, 0, -1) if lines[i].startswith(SIGN)), None)
    if at is None or not _rule(lines[at - 1]):
        return None
    box = [lines[at].removeprefix(SIGN)]
    for line in lines[at + 1 :]:
        if _rule(line):
            return " ".join(box).strip()
        box.append(line)
    return None


def is_empty(screen: str) -> bool:
    """Say whether the pane (read with its colours) ends in an input box with nothing in it."""
    return draft(screen) == ""


def _rule(line: str) -> bool:
    return line[:1] in _RULE and line[-1:] in _RULE


def words(card: str) -> str | None:
    """Return what the card's input box holds now, None when the pane shows none."""
    done = host.run("capture-pane", "-e", "-p", "-t", host.pane(card))
    return draft(done.stdout) if done.returncode == 0 else None


def ready(card: str) -> bool:
    """Say whether the card's live session shows an empty input box now."""
    return words(card) == ""
