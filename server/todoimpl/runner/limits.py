"""Plan limits: rate_limit_event parsing and the shared `<root>/limit-until` file."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from todoimpl import atomic
from todoimpl.usage.limits import UNTIL_FILE, limit_state

if TYPE_CHECKING:
    from pathlib import Path

FALLBACK_PAUSE = 1800.0


@dataclass(frozen=True)
class LimitInfo:
    """Top-level fields of one rate_limit_event."""

    status: str
    resets_at: float | None
    kind: str | None
    overage_status: str | None
    using_overage: bool = False


def _opt_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def parse_event(obj: dict[str, Any]) -> LimitInfo | None:  # noqa: D103
    info = obj.get("rate_limit_info")
    if not isinstance(info, dict):
        return None
    resets = info.get("resetsAt")
    return LimitInfo(
        status=_opt_str(info.get("status")) or "",
        resets_at=float(resets) if isinstance(resets, int | float) and not isinstance(resets, bool) else None,
        kind=_opt_str(info.get("rateLimitType")),
        overage_status=_opt_str(info.get("overageStatus")),
        using_overage=info.get("isUsingOverage") is True,
    )


def blocking(info: LimitInfo | None) -> bool:
    """Only the top-level status counts: `allowed_warning` events also carry overageStatus=rejected."""
    return info is not None and info.status == "rejected" and not info.using_overage


def _write(path: Path, text: str) -> None:
    atomic.write_text(path, text)


def write_until(root: Path, until: float) -> None:  # noqa: D103
    _write(root / UNTIL_FILE, f"{until}\n")


def active_until(root: Path, now: float) -> float | None:  # noqa: D103
    state = limit_state(root)
    return state.until if state.active(now) else None


def clear(root: Path) -> None:  # noqa: D103
    (root / UNTIL_FILE).unlink(missing_ok=True)
