"""Clicks that open something on kuhy's own screen; `ServiceBackend` binds them from here as its methods."""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.board.state import load, run_dir
from todoimpl.http.backend import BackendError
from todoimpl.term import madefiles, opener

if TYPE_CHECKING:
    from .backend import ServiceBackend

CONFLICT = "conflict"


def terminal(_backend: ServiceBackend, id8: str) -> None:
    """Open in terminal: a Terminator window attached to the card's tmux session (DOCS-term.md)."""
    try:
        opener.open_window(id8)
    except RuntimeError as exc:
        raise BackendError(CONFLICT, str(exc)) from exc


def _made(backend: ServiceBackend, id8: str, *, folder: bool) -> None:
    """Show the file the watch saved on the card, never a path from the request."""
    run = load(run_dir(backend.root, id8))
    path = run.extra.get("made") if run is not None else None
    try:
        madefiles.show(path if isinstance(path, str) else "", folder=folder)
    except RuntimeError as exc:
        raise BackendError(CONFLICT, str(exc)) from exc


def file(backend: ServiceBackend, id8: str) -> None:
    """Open the file the card's session made (7fedabfb-2)."""
    _made(backend, id8, folder=False)


def folder(backend: ServiceBackend, id8: str) -> None:
    """Open the folder that file is in."""
    _made(backend, id8, folder=True)
