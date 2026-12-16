"""Repos kuhy retired on 2026-12-07: their errors are not tracked, and the board never recreates one.

kuhy cut his GitHub repos from 102 to 36. Each old repo either went into a top-level folder of `kuhyx/archive`
(public) or `kuhyx/archive-private`, or was merged into another repo (hosts-blocker into
digital-wellbeing/hosts-blocker, CV into personal-website/CV). Then the original was deleted. Stale error
tickets still named them, and the board recreated 20 of them as empty private repos.
A kuhyx repo is retired when

    - it is a top-level folder of an archive repo (`ARCHIVES`), or
    - it is a line of ~/.config/todoImplementer/retired-repos (`$TODOIMPL_RETIRED`): `<name> <where it went>`,
      `#` starts a comment. This is for repos merged into another repo, which no archive folder names.

`runner/worktree.py` refuses to create a listed repo (an archived one is refused by `clone.archived_in`).
`errors/archive.py` and `umbrella/archived.py` treat a retired repo as archived: its error tickets are not
filed, and its open umbrella children are dropped. The archive folder listing is cached. A hit on a listing
older than `RECHECK` is asked again first: kuhy took testsAndMisc and pacman-yay-gui back out of the archive
the same evening, and a 6-hour-old listing would have kept them retired.

When gh does not answer, the last listing it gave stays (in memory, else the copy on disk at `cache_path`), and
gh is asked again after `RETRY` (T2690). Before, a failed ask erased the listing, every retired repo read as
live for `RETRY`, and the errors loop filed all their open no-limit reds again onto a new automatic note: 28
tickets of 20 archived repos at 2026-12-14 21:13, two minutes after a boot with no network yet, and again at
2026-12-16 10:50 while sessions rewrote the hosts file. With no listing ever kept, a repo still reads as live.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path

from todoimpl import atomic

from .state import run_root

OWNER = "kuhyx"
GH = "gh"
ARCHIVES = ("archive", "archive-private")
TTL = 6 * 3600.0  # seconds a folder listing holds: archiving is rare and kuhy's own act
RETRY = 600.0  # seconds before a failed listing is asked again
RECHECK = 300.0  # seconds a listing may be old and still retire a repo without being asked again
TIMEOUT = 30.0
_folders: dict[str, tuple[float, float, frozenset[str] | None]] = {}  # archive -> (answered, asked, names)
_lock = threading.Lock()


def list_path() -> Path:
    """Return the local list: `$TODOIMPL_RETIRED`, else ~/.config/todoImplementer/retired-repos."""
    given = os.environ.get("TODOIMPL_RETIRED")
    return Path(given) if given else Path.home() / ".config" / "todoImplementer" / "retired-repos"


def listed() -> dict[str, str]:
    """Return name (lower case) -> where it went, one entry per line of the local list; empty when missing."""
    try:
        text = list_path().read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        return {}
    found: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            name, _, where = line.partition(" ")
            found.setdefault(name.rpartition("/")[2].lower(), where.strip())
    return found


def _kuhy_name(repo: str | None) -> str | None:
    """Return the lower-case name of a kuhyx repo (or a bare name), None for another owner's or none."""
    if not repo:
        return None
    owner, _, name = repo.rpartition("/")
    return name.lower() if (owner or OWNER).lower() == OWNER and name else None


def merged(repo: str | None) -> str | None:
    """Say where a repo on the local list went, None when the list does not name it."""
    name = _kuhy_name(repo)
    if name is None or (where := listed().get(name)) is None:
        return None
    return f"{OWNER}/{name} was retired ({where or 'listed in ' + str(list_path())}) and deleted on GitHub"


def ask(archive: str) -> frozenset[str] | None:
    """Return the top-level folder names (lower case) of `kuhyx/<archive>`, None when gh gives no answer."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed tool, the repo path as one argument, no shell
            [GH, "api", f"repos/{OWNER}/{archive}/contents/", "--jq", '.[] | select(.type == "dir") | .name'],
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return None
    if done.returncode != 0:
        return None
    return frozenset(line.strip().lower() for line in done.stdout.splitlines() if line.strip())


def cache_path() -> Path:
    """Return the on-disk copy of the last listings: `$TODOIMPL_RETIRED_CACHE`, else `<run root>/archive-folders.json`."""
    given = os.environ.get("TODOIMPL_RETIRED_CACHE")
    return Path(given) if given else run_root() / "archive-folders.json"


def _kept(archive: str) -> frozenset[str] | None:
    """Return the archive's listing kept on disk, None when there is none (or it cannot be read)."""
    try:
        data = json.loads(cache_path().read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    names = data.get(archive) if isinstance(data, dict) else None
    return frozenset(str(n).lower() for n in names) if isinstance(names, list) else None


def _keep(archive: str, names: frozenset[str]) -> None:
    """Write the archive's listing to disk (best effort: a failed write keeps only the memory copy)."""
    path = cache_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    if data.get(archive) == sorted(names):
        return  # unchanged: no write each TTL
    data[archive] = sorted(names)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic.write_text(path, json.dumps(data, indent=1) + "\n", durable=False)
    except OSError:
        pass


def folders(archive: str, *, now: float | None = None, within: float = TTL) -> frozenset[str] | None:
    """Return an archive's folder names, asked again once older than `within`.

    A failed ask keeps the last listing (memory, else disk) and is not repeated before `RETRY` has passed.
    """
    at = time.monotonic() if now is None else now
    with _lock:
        hit = _folders.get(archive)
    if hit is not None:
        answered, asked, held = hit
        if at - answered <= within or (asked > answered and at - asked <= RETRY):
            return held
    names = ask(archive)
    if names is not None:
        _keep(archive, names)
        with _lock:
            _folders[archive] = (at, at, names)
        return names
    held = hit[2] if hit is not None and hit[2] is not None else _kept(archive)
    with _lock:
        _folders[archive] = (hit[0] if hit is not None else float("-inf"), at, held)
    return held


def reason(repo: str | None, *, now: float | None = None) -> str | None:
    """Say why a kuhyx repo is retired (listed, or an archive folder), None for a live or unknown one."""
    if (why := merged(repo)) is not None:
        return why
    name = _kuhy_name(repo)
    if name is None:
        return None
    for archive in ARCHIVES:
        names = folders(archive, now=now)
        if names is not None and name in names:
            names = folders(archive, now=now, within=RECHECK)  # still there? kuhy may have taken it back out
        if names is not None and name in names:
            return f"{OWNER}/{name} was retired into {OWNER}/{archive} and deleted on GitHub"
    return None


def forget() -> None:
    """Drop the cached folder listings (tests, and a freshly archived repo)."""
    with _lock:
        _folders.clear()
