"""Which repos the board offers to pick, and why it takes no task for one that is gone.

The picker listed the repo of every card there ever was, so 26 repos deleted from GitHub stood in it. kuhy
picked focus-guard there, and its card could only say that the repo was retired (kuhy, 2026-12-29: "if i cant
run it with a specific repo why offer it to me in the first place").
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import retired

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence


def _ours(repo: str) -> bool:
    return repo.partition("/")[0].lower() == retired.OWNER


def offered(cards: Iterable[str | None], known: Sequence[str]) -> list[str]:
    """Return `known` (GitHub's live repos) and the cards' repos that still exist, sorted.

    A kuhyx repo GitHub does not list is deleted or archived: no task can run there. Another owner's repo is not
    in that listing and stays. With no listing at all (gh never answered) nothing is proven gone.
    """
    live = {repo.lower() for repo in known}
    kept = {repo for repo in cards if repo and (not live or not _ours(repo) or repo.lower() in live)}
    return sorted({*kept, *known})


def gone(repo: str, known: Sequence[str]) -> str | None:
    """Say why no task can go to `repo`, None when one can (a name GitHub never had is a new project, T2377).

    GitHub's listing wins over the retired list: kuhyx/cv is on it, and a new kuhyx/cv exists since 2026-12-17.
    """
    if repo.lower() in {name.lower() for name in known}:
        return None
    why = retired.reason(repo)
    return None if why is None else f"{why}: pick another repo"
