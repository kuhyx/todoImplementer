"""The mark "credits exhausted until ..." under the run root, and the alert of the board."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from todoimpl import atomic
from todoimpl.relay.status import NOTIFY, STATUS, STUCK

if TYPE_CHECKING:
    from pathlib import Path

EXHAUSTED_FILE = "credits-exhausted"


def _write(path: Path, data: dict[str, Any]) -> None:
    atomic.write_text(path, json.dumps(data) + "\n")


def _read(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def mark_exhausted(root: Path, until: float, detail: str) -> None:
    """Record that the free credits ran out; it holds until `until` (the plan limit's end)."""
    _write(root / EXHAUSTED_FILE, {"until": until, "detail": detail[:300]})


def exhausted(root: Path, now: float) -> bool:
    """Return True while a recorded exhaustion has not yet reached its `until`."""
    until = _read(root / EXHAUSTED_FILE).get("until")
    return isinstance(until, int | float) and until > now


def active_alert(now: float) -> dict[str, Any] | None:
    """Return the board's `alert`, None when none holds.

    A relay that fails closed shows its cause, then a notification failure, then a list that is stuck
    (relay/status.py: STATUS, NOTIFY, STUCK).
    """
    return STATUS.alert(now) or NOTIFY.alert(now) or STUCK.alert(now)
