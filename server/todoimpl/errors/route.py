"""Where an error ticket goes (kuhy, 2026-12-08, T2687; before: T2641).

    archived repo  -> not tracked: no ticket, an open one is closed (`offfree.archived`)
    anything else  -> the ONE automatic note (`onenote.AUTO`, `Tier: sonnet`), worked by Sonnet

kuhy, 2026-12-08: "ALL automatic tasks (regardless of type or repo or private/public or difficulty) should be in
ONE TASK/NOTE, they should ALWAYS be done by CLAUDE SONNET, they should ALWAYS have LOWEST PRIORITY". The free
note (`Tier: free`), the private note (`Tier: haiku`) and ticket parts on repo cards are gone: the fold moves
what they still hold onto the automatic note. `FREE`, `PRIVATE` and `REPO` stay as names of those old routes,
so an old note is still recognised (and emptied).
"""

from __future__ import annotations

from typing import Final

from . import archive
from .marks import signatures

ARCHIVED: Final = "archived"
AUTO: Final = "auto"  # the one automatic note (T2687)
PRIVATE: Final = "private"  # the old private note's route (T2641): nothing is routed there any more
FREE: Final = "free"  # the old free note's route (T2623): nothing is routed there any more
REPO: Final = "repo"  # the old repo-card route: nothing is routed there any more


def of_keys(repo: str | None, keys: list[str]) -> str | None:
    """Return the route of tickets of `repo` with these keys; None when there are none."""
    if not keys:
        return None
    return ARCHIVED if archive.archived(repo) else AUTO


def of_key(repo: str | None, key: str) -> str:
    """Return the route of one ticket."""
    return of_keys(repo, [key]) or AUTO


def of_text(repo: str | None, text: str) -> str | None:
    """Return the route of a part's or child's text by its `Error-Signature:` lines; None for no ticket."""
    return of_keys(repo, signatures(text))
