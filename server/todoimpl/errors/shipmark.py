"""Tickets closed without a Ship are marked shipped: a Done manually click, a session's own close (`close.py`).

Since every card is a terminal session (a4dee20, Step 3 cut 3) the board ships nothing, and the Ship hook that
marked a closed ticket's error shipped (`runner/appfix.shipped`) went with it. Its entries stayed `ticket` for
ever: `settle` never told the source, never set `fixed_build`, so no regression could reopen them, and an
error still open at its source was filed again once its note closed (DOCS-errors.md, "After a Ship").

The commit is `origin/main` (or master) of the entry's checkout (`worktree.repo_dir`), fetched first: the
session pushed and deployed it before closing the ticket. A repo not cloned here has no commit, and appfix's
no-commit rule holds: only stray work, no-limit findings (a red or a cut step) and heavy builds count, as
their sources report them again when they come back; any other error closed so stays a `ticket`, never
`fixed` with no build to judge a later report by.
"""

from __future__ import annotations

import logging
import subprocess
from typing import TYPE_CHECKING

from todoimpl.runner.files import NeedsYouError
from todoimpl.runner.worktree import GitError, base_ref, git, repo_dir

from . import ledger, marks

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path

log = logging.getLogger("todoimpl.errors")
FETCH_TIMEOUT = 30.0  # one repo's `git fetch`: a slow network leaves the last fetched origin/main
STRAY_SUFFIX = "-stray"  # stray edits a deploy stashed (the former `runner/stray.SUFFIX`)
HEAVY_PREFIX = "heavy-"  # a heavy build the build slot times again


def no_commit_ok(key: str) -> bool:
    """Say whether a key counts as shipped with no commit: stray work, a no-limit finding, a heavy build."""
    sig = key.partition(":")[2]
    return sig.endswith(STRAY_SUFFIX) or marks.nolimit_key(key) or sig.startswith(HEAVY_PREFIX)


def origin_head(repo: str) -> str:
    """Return the checkout's `origin/main` (or master) after a fetch; empty when not cloned or it has none."""
    try:
        checkout = repo_dir(repo)
        ref, branch = base_ref(checkout)
    except NeedsYouError, GitError, OSError, subprocess.SubprocessError:
        return ""
    try:
        git(checkout, "fetch", "--quiet", "origin", branch, check=False, timeout=FETCH_TIMEOUT)
    except GitError, OSError, subprocess.SubprocessError:  # offline or slow: the last fetched ref serves
        log.info("shipmark: no fetch in %s, using the last %s", checkout, ref)
    try:
        found = git(checkout, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
    except GitError, OSError, subprocess.SubprocessError:
        return ""
    return found.stdout.strip() if found.returncode == 0 else ""


def mark(
    root: Path, texts: Iterable[str], now: float, head: Callable[[str], str] | None = None
) -> dict[str, str]:
    """Mark the `Error-Signature:` keys of the texts shipped, per repo; return each key's outcome.

    Only `ticket` entries move (`ledger.mark_shipped`); a key the ledger lacks or already moved is reported
    as it is. `head` gives a repo's commit (`origin_head`).
    """
    head = head or origin_head
    keys = list(dict.fromkeys(key for text in texts for key in marks.signatures(text)))
    data = ledger.load(root)
    outcome: dict[str, str] = {}
    per_repo: dict[str, list[str]] = {}
    for key in keys:
        entry = data.get(key)
        if entry is None:
            outcome[key] = "no ledger entry"
        elif entry.get("state") != "ticket":
            outcome[key] = f"already {entry.get('state')}"
        else:
            per_repo.setdefault(str(entry.get("repo") or ""), []).append(key)
    for repo, found in per_repo.items():
        commit = head(repo) if repo else ""
        ship = [key for key in found if commit or no_commit_ok(key)]
        if ship:
            ledger.mark_shipped(root, ship, commit, now)
        for key in found:
            outcome[key] = (
                f"shipped at {commit[:12] or 'no commit'}"
                if key in ship
                else f"kept a ticket: {repo or 'no repo'} has no checkout here, so no commit"
            )
    return outcome


def mark_quietly(root: Path, texts: list[str], now: float) -> None:
    """`mark` for a click's own thread: a failure is logged, never raised."""
    try:
        for key, what in mark(root, texts, now).items():
            log.info("shipmark %s: %s", key, what)
    except Exception:
        log.exception("shipmark: the closed tickets were not marked shipped")
