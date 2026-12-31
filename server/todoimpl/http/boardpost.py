"""POSTs of no card: global settings (`settings`), a note of the archive (`archive`), and the OmniRoute reconnect
panel (`gateway`, T2636).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import archive, gateway, settings

if TYPE_CHECKING:
    from collections.abc import Callable

    from .backend import Backend
    from .reply import Reply


def route(path: str, backend: Backend, raw: bytes) -> Callable[[], Reply] | None:
    """Return the handler for a board-wide POST path, None for any other path."""
    if path == settings.PATH:
        return lambda: settings.handle(backend, raw)
    if path == settings.OVERRIDE_PATH:
        return lambda: settings.handle_override(backend, raw)
    if path == archive.SET_PATH:
        return lambda: archive.handle(backend, raw)
    if found := gateway.POST_PATH.fullmatch(path):
        return lambda: gateway.handle_post(found, raw)
    return None
