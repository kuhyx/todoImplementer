"""Since when each part no session was told of has read the same, kept over a restart of the board.

`autosend.py` waits until a part is quiet, as kuhy may still be typing it in the todo app. In memory alone
that wait began anew with each restart: a part of 2026-12-29 took 8.5 min to reach its session (21b9c44a-0).
A part a form of the board wrote is complete at once: `press` marks it, and the loop sends it when it can.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from todoimpl.runner.files import read_json, write_json

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

FILE = "new-parts.json"
PRESSED = 0.0  # since ever: no wait
_LOCK = threading.Lock()

Since = dict[tuple[str, str], float]  # (card, digest of a new part's text) -> first seen


def load(root: Path) -> Since:
    """Return what is on disk; a file that does not read counts as empty (each wait starts now)."""
    raw = read_json(root / FILE)
    cards = raw.items() if isinstance(raw, dict) else ()
    return {
        (card, digest): float(at)
        for card, parts in cards
        if isinstance(parts, dict)
        for digest, at in parts.items()
        if isinstance(at, (int, float))
    }


def _write(root: Path, since: Since) -> None:
    out: dict[str, dict[str, float]] = {}
    for (card, digest), at in since.items():
        out.setdefault(card, {})[digest] = at
    write_json(root / FILE, out)


def keep(root: Path, before: Since, seen: Since) -> None:
    """Store what a look saw; a part pressed while it looked (it read `before`) stays pressed."""
    with _LOCK:
        now = load(root)
        late = {key: at for key, at in now.items() if at == PRESSED and before.get(key) != PRESSED}
        if (new := {**seen, **late}) != now:
            _write(root, new)


def press(root: Path, card: str, digests: Iterable[str]) -> None:
    """Record that these parts of the card are complete: the loop sends them once the session takes typing."""
    with _LOCK:
        _write(root, {**load(root), **{(card, digest): PRESSED for digest in digests}})
