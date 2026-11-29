"""Where an error ticket goes, and which model works it (kuhy, 2026-11-30, T2641).

    archived repo            -> not tracked: no ticket, an open one is closed (`offfree.archived`)
    private repo             -> the one private note (`onenote.PRIVATE`, `Tier: haiku`), worked by Haiku
    public, free-model work  -> the one free note (`onenote.FREE`): no-limit reds, slow steps, heavy builds
    public, anything else    -> the repo's own card, worked by Sonnet: other apps' reports (kartka's reader
                                waits), the board's own stalls and builds

Visibility comes from `freeok.public` (unknown counts as private, so it runs on Claude, never free).
"""

from __future__ import annotations

from typing import Final

from todoimpl.runner import freeok

from . import archive
from .marks import free_key, signatures

ARCHIVED: Final = "archived"
PRIVATE: Final = "private"
FREE: Final = "free"
REPO: Final = "repo"


def of_keys(repo: str | None, keys: list[str]) -> str | None:
    """Return the route of tickets of `repo` with these keys; None when there are none."""
    if not keys:
        return None
    if archive.archived(repo):
        return ARCHIVED
    if not freeok.public(repo):
        return PRIVATE
    return FREE if all(free_key(key) for key in keys) else REPO


def of_key(repo: str | None, key: str) -> str:
    """Return the route of one ticket."""
    return of_keys(repo, [key]) or REPO


def of_text(repo: str | None, text: str) -> str | None:
    """Return the route of a part's or child's text by its `Error-Signature:` lines; None for no ticket."""
    return of_keys(repo, signatures(text))
