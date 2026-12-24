"""POST /api/settings/*: `ServiceBackend` binds `credits_fallback` and `run_override` from here as its methods."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from todoimpl import runoverride
from todoimpl.credits import route, setting

if TYPE_CHECKING:
    from .backend import ServiceBackend


def credits_fallback(backend: ServiceBackend, *, enabled: bool) -> dict[str, Any]:
    """Store the global setting, return the fresh credits object."""
    setting.set_enabled(value=enabled)
    return route.view(backend.root, backend._clock())  # noqa: SLF001 - the backend's own clock


def run_override(backend: ServiceBackend, *, model: str, effort: str, hours: float | None) -> dict[str, Any]:
    """Store kuhy's temporary default for every card, return the board's fresh `run_override`."""
    now = backend._clock()  # noqa: SLF001 - the backend's own clock
    runoverride.save(model, effort, hours, now)
    return runoverride.view(now)
