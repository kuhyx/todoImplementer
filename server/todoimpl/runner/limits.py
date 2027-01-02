"""Plan limits: the shared `<root>/limit-until` file."""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl import atomic
from todoimpl.usage.limits import UNTIL_FILE, limit_state

if TYPE_CHECKING:
    from pathlib import Path


def _write(path: Path, text: str) -> None:
    atomic.write_text(path, text)


def write_until(root: Path, until: float) -> None:  # noqa: D103
    _write(root / UNTIL_FILE, f"{until}\n")


def active_until(root: Path, now: float) -> float | None:  # noqa: D103
    state = limit_state(root)
    return state.until if state.active(now) else None


def clear(root: Path) -> None:  # noqa: D103
    (root / UNTIL_FILE).unlink(missing_ok=True)
