"""Type into a card's session the way kuhy does: a bracketed paste, then Enter.

Mid-turn Claude Code queues the message and takes it at the next tool call, as when he types in the terminal.

A pane scrolled back with the wheel stays in tmux's copy mode, its window closed or not: a paste passes, and tmux
eats every key. Two of kuhy's messages sat in Claude's box that way while the app said sent (f5c8036b-0,
2027-01-01). So each key first ends that mode, and a message counts as sent once the box let go of it.
"""

from __future__ import annotations

import contextlib
import json
import os
import time
from pathlib import Path
from typing import Any

from todoimpl import atomic

from . import host, inputbox

BUFFER = "todoimpl-send"
CONFIRM = "Switch model?"  # Claude Code's dialog for a model switch mid-conversation
CONFIRM_WAIT = 3.0
SAVE_WAIT = 3.0  # after a confirmed switch: how long to watch settings.json for Claude Code's write
SHOW_WAIT = 1.0  # how long a paste may take to show in the input box
ENTER_WAITS = (1.0, 5.0)  # after each Enter: how long the box may hold the message
NOT_TAKEN = "Claude's input box still holds the message: Enter did not send it. Send it again"
ABSENT = object()  # settings.json had no "model" key


def press(card: str, key: str) -> None:
    """Press one key in the card's session, scrolled back or not. Raises RuntimeError when tmux refuses."""
    target = host.pane(card)
    host.run("copy-mode", "-q", "-t", target)
    _tmux("send-keys", "-t", target, key)


def send(card: str, text: str) -> None:
    """Paste `text` into the card's session and press Enter until its input box lets go of it.

    Raises RuntimeError when tmux refuses or the box keeps the message.
    """
    # a send the box kept is there already: a second paste would put it in twice
    if not _bare(inputbox.words(card) or "").endswith(_bare(text) or "\0"):
        _tmux("load-buffer", "-b", BUFFER, "-", stdin=text)
        _tmux("paste-buffer", "-p", "-d", "-b", BUFFER, "-t", host.pane(card))
        _until(card, SHOW_WAIT, empty=False)
    for wait in ENTER_WAITS:
        press(card, "Enter")
        if _until(card, wait, empty=True):
            return
    raise RuntimeError(NOT_TAKEN)


def _until(card: str, wait: float, *, empty: bool) -> bool:
    """Watch the input box until it is empty (or holds words); True at once when the pane shows no box."""
    deadline = time.monotonic() + wait
    while (words := inputbox.words(card)) is not None and (words == "") is not empty:
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
    return True


def _bare(text: str) -> str:
    return "".join(text.split())  # the box wraps its lines


def _tmux(*args: str, stdin: str | None = None) -> None:
    done = host.run(*args, stdin=stdin)
    if done.returncode != 0:
        msg = f"tmux {args[0]} failed: {done.stderr.strip()[:300]}"
        raise RuntimeError(msg)


def model(card: str, name: str, *, wait: float | None = None) -> None:
    """Switch the session's model, as `/model <name>` typed in the terminal.

    With history, Claude Code asks "Switch model?" (its first choice is Yes): the pick confirms it with Enter.
    A fresh session switches at once, and no dialog comes within `wait` seconds (default CONFIRM_WAIT).

    `/model` also saves the pick as kuhy's default for every new session (settings.json "model"): a card pick
    once made his next sessions start on Haiku. The default he had is put back; the card keeps its pick.
    """
    path = settings_path()
    before = _read(path)
    send(card, f"/model {name}")
    deadline = time.monotonic() + (CONFIRM_WAIT if wait is None else wait)
    confirmed = False
    while time.monotonic() < deadline:
        if before is not None and _model(_read(path)) != _model(before):
            break  # a fresh session switched at once and saved it
        shown = host.run("capture-pane", "-p", "-t", host.pane(card)).stdout
        if CONFIRM in shown:
            press(card, "Enter")
            confirmed = True
            break
        time.sleep(0.2)
    if before is not None:
        restore_default(path, _model(before), wait=SAVE_WAIT if confirmed else 0.0)


def effort(card: str, level: str, *, wait: float | None = None) -> None:
    """Set the session's reasoning effort, as `/effort <level>` typed in the terminal (no dialog, b5c887e4-0).

    Claude Code also saves it as his default for that model (settings.json `modelSettings.<model>.effortLevel`,
    seen on 2.1.353): the levels he had are put back once it wrote; the card keeps its own.
    """
    path = settings_path()
    before = _read(path)
    send(card, f"/effort {level}")
    if before is None:
        return
    deadline = time.monotonic() + (SAVE_WAIT if wait is None else wait)
    while time.monotonic() < deadline:
        now = _read(path)
        if now is not None and _levels(now) != _levels(before):
            _put_levels(path, now, before)
            return
        time.sleep(0.1)


def _levels(data: dict[str, Any]) -> tuple[object, object]:
    return data.get("effortLevel", ABSENT), data.get("modelSettings", ABSENT)


def _put_levels(path: Path, now: dict[str, Any], before: dict[str, Any]) -> None:
    """Write back his `effortLevel` and `modelSettings`, leaving every other key as Claude Code left it."""
    for key, value in zip(("effortLevel", "modelSettings"), _levels(before), strict=True):
        if value is ABSENT:
            now.pop(key, None)
        else:
            now[key] = value
    atomic.write_text(path, json.dumps(now, indent=2, ensure_ascii=False) + "\n")


def settings_path() -> Path:
    """Claude Code's user settings, where `/model` saves the default."""
    root = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(root) if root else Path.home() / ".claude") / "settings.json"


def default_model() -> str | None:
    """Return the model his settings give a new session, None when they name none."""
    found = _model(_read(settings_path()))
    return found if isinstance(found, str) and found else None


def _read(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    return data if isinstance(data, dict) else None


def _model(data: dict[str, Any] | None) -> object:
    return ABSENT if data is None else data.get("model", ABSENT)


def restore_default(path: Path, saved: object, *, wait: float) -> bool:
    """Put settings.json "model" back to `saved` once it differs, watching up to `wait` s; True when written.

    Only that key changes; the file is written the way Claude Code writes it (2-space indent, UTF-8, newline).
    """
    deadline = time.monotonic() + wait
    while True:
        now = _read(path)
        if now is not None and _model(now) != saved:
            break
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)
    if saved is ABSENT:
        now.pop("model", None)
    else:
        now["model"] = saved
    atomic.write_text(path, json.dumps(now, indent=2, ensure_ascii=False) + "\n")
    return True


def escape(card: str) -> None:
    """Press Escape: the running turn stops, as when kuhy presses it."""
    with contextlib.suppress(RuntimeError):  # no session: nothing runs
        press(card, "Escape")
