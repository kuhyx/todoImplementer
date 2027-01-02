"""An `all_repos` note becomes an umbrella note in place (DOCS-umbrella.md): one child per touched repo.

The repos are filtered by a fact, not by the model: `git grep -F <token>` in each local clone (inside `path`
when given), so "repos whose CI has a package-version check" means the repos whose `.github` has the literal.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl import notesize
from todoimpl.board.repos import is_clone_of, repo_path
from todoimpl.umbrella.note import every_repo

if TYPE_CHECKING:
    from collections.abc import Callable

TIMEOUT_S = 20.0
GREP_MATCH = 0


def has_token(clone: Path, token: str, path: str | None) -> bool:
    """Say whether `git grep -F token` finds it in the clone (in `path` when given); errors read as no."""
    argv = ["git", "grep", "-q", "-F", "-e", token, "--", path or "."]
    try:
        proc = subprocess.run(  # noqa: S603 - argv list, no shell
            argv, cwd=clone, capture_output=True, timeout=TIMEOUT_S, check=False
        )  # fmt: skip
    except subprocess.TimeoutExpired, OSError:
        return False
    return proc.returncode == GREP_MATCH


def matching(
    repos: list[str],
    token: str | None,
    path: str | None,
    find: Callable[[str], Path] = repo_path,
    grep: Callable[[Path, str, str | None], bool] = has_token,
) -> list[str]:
    """Return the repos with a local clone that the change touches (every cloned repo without a token)."""
    out = []
    for repo in repos:
        clone = find(repo)
        if is_clone_of(clone, repo) and (token is None or grep(clone, token, path)):
            out.append(repo)
    return out


def workflow_names(repos: list[str], find: Callable[[str], Path] = repo_path, limit: int = 40) -> list[str]:
    """Return `<file name> (<repos having it>)` for the CI files of the local clones, most common first.

    The classifier cannot see the repos; these names let it pick a real token (`freshness`) for `git grep`.
    """
    counts: dict[str, int] = {}
    for repo in repos:
        clone = find(repo)
        if not is_clone_of(clone, repo):
            continue
        for item in sorted((clone / ".github" / "workflows").glob("*")):
            counts[item.name] = counts.get(item.name, 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    return [f"{name} ({count})" for name, count in ranked[:limit]]


def body(title: str, text: str, repos: list[str], note: str) -> str:
    """Return the umbrella body: the marker, the ask once and a checkbox per repo (`note.every_repo`)."""
    return every_repo(f"{title}\n\n{text}", repos, note)


def too_big(title: str, body: str, repos: list[str]) -> str | None:
    """Return why the umbrella is over the note cap, naming what the note's text and the repo list take."""
    if notesize.fits_note(title, body):
        return None
    listed = notesize.size(*(f"- [ ] {repo} (12345678)\n" for repo in repos))
    return (
        f"the text and its list of {len(repos)} repos ({listed / 1024:.1f} KB) do not fit in one "
        f"{notesize.MAX_BYTES // 1024} KB note: shorten the text"
    )
