"""What the credit REPL (`term/creditrepl.py`) reads from the terminal, prices and prints.

`Keys` turns raw tty bytes (cbreak, bracketed paste on) into events; `Meter` prices a turn live at list price;
`tool_line` / `result_line` are the one-line views of a tool call and its result, as Claude Code shows them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from todoimpl.credits import prices, setting

PASTE_ON, PASTE_OFF = "\x1b[?2004h", "\x1b[?2004l"
PASTE_START, PASTE_END = "\x1b[200~", "\x1b[201~"
ESC, BACKSPACES, ENTERS = "\x1b", ("\x7f", "\x08"), ("\r", "\n")
RESULT_CHARS = 160


@dataclass
class Keys:
    """Turn raw terminal bytes into events: typed text, a whole paste, Enter, Backspace, Escape."""

    pasting: bool = False
    paste: list[str] = field(default_factory=list)

    def feed(self, data: str) -> list[tuple[str, str]]:
        """Return the events in `data`: ("text"|"paste", s), ("enter", ""), ("back", ""), ("esc", "")."""
        out: list[tuple[str, str]] = []
        i = 0
        while i < len(data):
            if self.pasting:
                end = data.find(PASTE_END, i)
                self.paste.append(data[i:] if end < 0 else data[i:end])
                if end < 0:
                    break
                out.append(("paste", "".join(self.paste)))
                self.paste, self.pasting, i = [], False, end + len(PASTE_END)
            elif data.startswith(PASTE_START, i):
                self.pasting, i = True, i + len(PASTE_START)
            elif data[i] == ESC:
                if i == len(data) - 1:
                    out.append(("esc", ""))
                i = _skip_sequence(data, i)  # an arrow key or the like: ignored
            elif data[i] in ENTERS:
                out.append(("enter", ""))
                i += 2 if data.startswith("\r\n", i) else 1
            elif data[i] in BACKSPACES:
                out.append(("back", ""))
                i += 1
            else:
                j = i
                while j < len(data) and data[j] not in (ESC, *ENTERS, *BACKSPACES):
                    j += 1
                out.append(("text", data[i:j]))
                i = j
        return out


def _skip_sequence(data: str, i: int) -> int:
    """Return the index after the escape sequence at `i` (CSI or SS3, else the ESC and one character)."""
    if i + 1 < len(data) and data[i + 1] in "[O":
        j = i + 2
        while j < len(data) and not ("@" <= data[j] <= "~"):
            j += 1
        return j + 1
    return i + 2


@dataclass
class Meter:
    """The live cost of one turn: each API message counted once at its model's list price."""

    model: str
    by_message: dict[str, float] = field(default_factory=dict)

    def add(self, message_id: str | None, model: str | None, usage: dict[str, Any] | None) -> float:
        """Count one assistant message (a message split into blocks repeats its usage: the dearest wins)."""
        if isinstance(usage, dict):
            key = message_id or f"anon-{len(self.by_message)}"
            cost = prices.cost(model or self.model, usage, setting.cost_factor())
            self.by_message[key] = max(cost, self.by_message.get(key, 0.0))
        return self.total

    @property
    def total(self) -> float:  # noqa: D102
        return sum(self.by_message.values())


def tool_line(name: str, args: dict[str, Any]) -> str:
    """Return one line for a tool call: its name and the first argument that says the most."""
    for key in ("command", "file_path", "pattern", "url", "description", "prompt"):
        value = args.get(key)
        if isinstance(value, str) and value:
            return f"● {name}({value.splitlines()[0][:RESULT_CHARS]})"
    return f"● {name}"


def result_line(content: Any) -> str:  # noqa: ANN401 - the SDK's block content
    """Return one line for a tool result: its first text line and how many lines it had."""
    text = content if isinstance(content, str) else ""
    if isinstance(content, list):
        text = "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    lines = text.splitlines() or [""]
    more = f" (+{len(lines) - 1} lines)" if len(lines) > 1 else ""
    return f"  ⎿ {lines[0][:RESULT_CHARS]}{more}"
