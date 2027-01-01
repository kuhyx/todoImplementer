"""A message counts as sent only once Claude's input box let go of it (f5c8036b-0)."""

from __future__ import annotations

import subprocess

import pytest
from todoimpl.term import host, keys

RULE = "─" * 40


class Box:
    """A Claude whose input box takes a paste and lets go of it at the `takes`-th Enter (0: never)."""

    def __init__(self, takes: int, words: str = "") -> None:
        self.takes, self.words = takes, words
        self.buffer = ""
        self.enters = 0
        self.sent: list[str] = []

    def run(self, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
        """Answer tmux."""
        shown = ""
        if args[0] == "load-buffer":
            self.buffer = stdin or ""
        elif args[0] == "paste-buffer":
            self.words += self.buffer
        elif args[0] == "send-keys":
            self.enters += 1
            if self.enters == self.takes:
                self.sent.append(self.words)
                self.words = ""
        elif args[0] == "capture-pane":
            wrapped = "\n  ".join(self.words[i : i + 30] for i in range(0, len(self.words) or 1, 30))
            shown = f"● done\n{RULE}\n❯ {wrapped}\n{RULE}\n  bypass permissions on\n"
        return subprocess.CompletedProcess(args, 0, stdout=shown, stderr="")


def _box(monkeypatch: pytest.MonkeyPatch, takes: int, words: str = "") -> Box:
    box = Box(takes, words)
    monkeypatch.setattr(host, "run", box.run)
    monkeypatch.setattr(keys, "ENTER_WAITS", (0.1, 0.1))
    return box


@pytest.mark.parametrize("takes", [1, 2])
def test_enter_is_pressed_until_the_box_lets_go(monkeypatch: pytest.MonkeyPatch, takes: int) -> None:
    box = _box(monkeypatch, takes)
    keys.send("c-0", "1. done 2. i would like the app to do it")
    assert box.sent == ["1. done 2. i would like the app to do it"]
    assert box.enters == takes


def test_a_message_the_box_keeps_is_refused_and_not_pasted_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    box = _box(monkeypatch, 0)
    text = "1. done 2. i would like the app to do it once it gets an email"
    with pytest.raises(RuntimeError, match="still holds the message"):
        keys.send("c-0", text)
    box.takes = box.enters + 1  # it takes keys again: his next tap sends what is there
    keys.send("c-0", text)
    assert box.sent == [text]
