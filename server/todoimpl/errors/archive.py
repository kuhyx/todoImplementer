"""Is a ticket's repo archived? Cached: the errors loop asks GitHub once per TTL, not once per ticket (T2641).

kuhy, 2026-11-30: an archived repo's errors stop being tracked (europe-county-map, sims3-clone sat in Backlog
with a no-limit red each). One `gh repo list` answers every kuhyx repo; another owner's repo (Sepci0/
cleanup-plate) is asked alone (`umbrella/archived.py`). Any failure reads "not archived", so a ticket is
never lost to a network blip; a failed listing or a failed single ask is tried again after `RETRY`, never held
for the whole `TTL` (T2664: at boot, before the network was up, archived repos read as live for 6 h and their
no-limit reds were filed again and again on new free notes, which the drive then dropped).
"""

from __future__ import annotations

import json
import subprocess
import threading
import time
from typing import TYPE_CHECKING

from todoimpl.board import retired
from todoimpl.umbrella import archived as one_repo

if TYPE_CHECKING:
    from collections.abc import Callable

OWNER = "kuhyx"
TTL = 6 * 3600.0  # seconds an answer holds: archiving is rare and kuhy's own act
RETRY = 600.0  # seconds before a failed listing is asked again
TIMEOUT = 30.0
_cache: dict[str, tuple[float, bool]] = {}
_listed = {"at": float("-inf")}
_lock = threading.Lock()


def listing() -> dict[str, bool] | None:
    """Return `owner/name` (lower case) -> archived for every kuhyx repo, None when gh does not answer."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed tool and arguments, no shell
            [one_repo.GH, "repo", "list", OWNER, "--limit", "1000", "--json", "nameWithOwner,isArchived"],
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            check=False,
        )
        rows = json.loads(done.stdout) if done.returncode == 0 else None
    except OSError, subprocess.SubprocessError, ValueError:
        return None
    if not isinstance(rows, list):
        return None
    return {
        str(row["nameWithOwner"]).lower(): bool(row.get("isArchived"))
        for row in rows
        if isinstance(row, dict) and row.get("nameWithOwner")
    }


def ask_one(repo: str) -> bool | None:
    """Ask GitHub about one repo (another owner's, or one the listing missed); None for no answer."""
    return one_repo.answer(repo)


def archived(
    repo: str | None,
    *,
    clock: Callable[[], float] = time.monotonic,
    listed: Callable[[], dict[str, bool] | None] | None = None,
    ask: Callable[[str], bool | None] | None = None,
) -> bool:
    """Say whether GitHub has `repo` archived or kuhy retired it; unknown, no repo or no answer reads live."""
    if not repo:
        return False
    if retired.reason(repo) is not None:  # deleted into kuhyx/archive or merged away (`board/retired.py`)
        return True
    key, now = repo.lower(), clock()
    with _lock:
        if now - _listed["at"] > TTL:
            rows = (listed or listing)()
            _listed["at"] = now if rows is not None else now - TTL + RETRY
            _cache.update({name: (now, flag) for name, flag in (rows or {}).items()})
        hit = _cache.get(key)
        if hit is not None and now - hit[0] <= TTL:
            return hit[1]
        said = (ask or ask_one)(repo)
        _cache[key] = (now, said) if said is not None else (now - TTL + RETRY, False)  # no answer: soon again
        return bool(said)


def forget() -> None:
    """Drop every cached answer (tests, and a later listing asks again)."""
    with _lock:
        _cache.clear()
        _listed["at"] = float("-inf")
