"""A repo kuhy does not own runs on Opus 5.5, automatic tickets too (kuhy, 2026-12-05, T2659).

kuhy: "repos that are NOT MINE, should ALWAYS get opus 5.5 to fix them EVEN IF they are automatic tasks".
A repo is kuhy's when its owner is `kuhyx` (or it is a bare name, which the board reads as his). Any other
owner (`Sepci0/cleanup-plate`) is foreign: every turn of its card or umbrella child runs Opus 5.5 over the
ticket model (Haiku), the Haiku rescue and its Sonnet escalation, and it never takes the free route. Only
kuhy's own pick in the card's model picker (`model_pin`) still wins.
"""

from __future__ import annotations


from todoimpl import modelfeed
from todoimpl.board.repos import OWNER


def opus() -> str:
    """Return the model a repo kuhy does not own runs on: the newest Opus."""
    return modelfeed.newest("opus")


def foreign(repo: str | None) -> bool:
    """Say whether `repo` (`owner/name`) belongs to someone other than kuhy; no repo or a bare name is his."""
    if not repo or "/" not in repo:
        return False
    owner = repo.split("/", 1)[0].strip().lower()
    return bool(owner) and owner != OWNER


def model(repo: str | None) -> str | None:
    """Return the newest Opus for a foreign repo, None for kuhy's own (its turns keep their usual model)."""
    return opus() if foreign(repo) else None
