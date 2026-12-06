"""A deploy whose pull git refuses because kuhy's checkout diverged from origin (T2671).

Live (2026-12-05): ~/src/draft-studio held one unpushed commit of kuhy's ("Add the MIT license") while
origin moved on 4 commits, so `git pull --ff-only` in two children's deploys (a0aa663f-12, -15) failed
"Diverging branches can't be fast-forwarded" and both children failed. A clean checkout is rebased onto
origin (kuhy's commits stay, on top; nothing is pushed) and the deploy runs again. A dirty checkout or a
rebase conflict is left as it was.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .worktree import git

if TYPE_CHECKING:
    from pathlib import Path

DIVERGED = re.compile(
    r"Diverging branches can't be fast-forwarded|Not possible to fast-forward", re.IGNORECASE
)


def diverged(tail: str) -> bool:
    """Say whether the deploy's pull stopped because the checkout and its upstream diverged."""
    return DIVERGED.search(tail) is not None


def heal(checkout: Path) -> str | None:
    """Rebase a clean checkout's own commits onto its upstream; return what was done, None when not."""
    if git(checkout, "status", "--porcelain", check=False).stdout.strip():
        return None
    if git(checkout, "fetch", "--quiet", check=False).returncode != 0:
        return None
    upstream = git(checkout, "rev-parse", "--abbrev-ref", "@{upstream}", check=False).stdout.strip()
    if not upstream:
        return None
    ahead = git(checkout, "rev-list", "--count", f"{upstream}..HEAD", check=False).stdout.strip() or "0"
    if git(checkout, "rebase", "--quiet", upstream, check=False).returncode != 0:
        git(checkout, "rebase", "--abort", check=False)
        return None
    return f"{checkout}: {ahead} local commit(s) rebased onto {upstream} so the pull could fast-forward"
