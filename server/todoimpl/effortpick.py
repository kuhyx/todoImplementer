"""Which reasoning effort kuhy pins a card to: the drawer's effort picker beside the model one.

kuhy (2026-12-20, b5c887e4-0): 'wth is "model: done"??? It should allow me to choose model and effort here'.
The pin lives in `state.extra.effort_pin` (a card with no run: `<run dir>/effort.json`, moved into the run at
Start, as `runner/prepin` moves the model). Unpinned, a session runs at the effort Claude Code takes from his
settings for its model (`term/effort.py`); pinned, `claude --effort <level>` (the SDK's `effort` on the credits).
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, Final

from todoimpl.runner.files import read_json, write_json

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState

LEVELS: Final = ("low", "medium", "high", "xhigh", "max")  # claude 2.1.353 `--effort`
DEFAULT: Final = "default"  # drops the pin: his settings decide again
IDS: Final = (*LEVELS, DEFAULT)
PIN: Final = "effort_pin"  # state.extra key
FILE: Final = "effort.json"  # a card with no run yet
FALLBACK: Final = "high"  # what Claude Code runs at when his settings name no level


def pinned(st: RunState | None) -> str | None:
    """Return the level the run is pinned to, None when his settings decide."""
    level = st.extra.get(PIN) if st is not None else None
    return level if level in LEVELS else None


def pin(st: RunState, level: str) -> None:
    """Pin the run to `level`; `default` drops the pin."""
    if level == DEFAULT:
        st.extra.pop(PIN, None)
    else:
        st.extra[PIN] = level


def read(directory: Path | str) -> str | None:
    """Return the level saved before Start, None when there is none."""
    saved: Any = read_json(os.path.join(directory, FILE))  # noqa: PTH118 - every card of every board asks
    level = saved.get("effort") if isinstance(saved, dict) else None
    return level if level in LEVELS else None


def read_card(root: Path, card: str) -> str | None:
    """Return the level saved for `card` under the run root (the board's `Context.effort`)."""
    return read(os.path.join(root, card))  # noqa: PTH118 - no Path per card


def save(directory: Path, level: str) -> None:
    """Save a pick made before Start; `default` drops it."""
    if level == DEFAULT:
        (directory / FILE).unlink(missing_ok=True)
    else:
        write_json(directory / FILE, {"effort": level})


def adopt(st: RunState, directory: Path) -> None:
    """Move a pick saved before Start into the run's pin."""
    if (level := read(directory)) is not None:
        st.extra[PIN] = level
    (directory / FILE).unlink(missing_ok=True)


def choices(settings: str | None) -> list[dict[str, str]]:
    """Return the picker's choices; the level his settings give the model carries the note `default`."""
    usual = settings if settings in LEVELS else FALLBACK
    return [{"id": lv, "label": lv} | ({"note": "default"} if lv == usual else {}) for lv in LEVELS]
