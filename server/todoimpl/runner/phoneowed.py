"""Repos whose last deploy ran on an emulator: the Pixel gets them once it attaches (T2635, DOCS-errors.md).

`<root>/phone_owed.json` maps a repo to `{command, commit, since, tries}`, and to `running` while its Pixel
deploy runs. When the phone watcher sees the Pixel, `pay` starts each owed deploy as its own deploy unit
(`deploy._start`). The unit runs in `<root>/phoneowed-<repo>/wt`, a detached worktree at origin's newest
commit, so a later push is deployed as well. A green deploy drops the entry. A deploy that misses the Pixel
again (exit 30) waits for the next attach. Any other red is counted, and after `MAX_TRIES` the entry moves to
`given_up` with its tail, which the log names too.
"""

from __future__ import annotations

import contextlib
import json
import logging
import shutil
import threading
from typing import TYPE_CHECKING, Any

from .deployhost import DEPLOY_DIR, EXIT_FILE
from .deployline import is_none
from .emudeploy import PHONE_EXIT
from .files import NeedsYouError, read_json, write_json

if TYPE_CHECKING:
    from pathlib import Path

log = logging.getLogger("todoimpl.runner")
FILE = "phone_owed.json"
DIR_PREFIX = "phoneowed-"
MAX_TRIES = 3  # red Pixel deploys (the Pixel attached) before the entry needs kuhy
WAIT = 14400.0 + 120.0  # a running entry whose record never came is started again (deploy.WAIT)
BACKOFF = 60.0  # s per try before a red entry starts again
_lock = threading.Lock()


def _read(root: Path) -> dict[str, Any]:
    data = read_json(root / FILE)
    return data if isinstance(data, dict) else {}


def owed(root: Path) -> dict[str, dict[str, Any]]:
    """Return the repos the Pixel is owed a deploy of (repo: entry)."""
    with _lock:
        return {k: v for k, v in _read(root).items() if k != "given_up" and isinstance(v, dict)}


def owe(root: Path, repo: str, command: str, commit: str, now: float) -> None:
    """Put `repo` on the list: its deploy of `commit` ran on an emulator, the Pixel is still missing it."""
    with _lock:
        data = _read(root)
        found = data.get(repo)
        old: dict[str, Any] = found if isinstance(found, dict) else {}
        entry = {"command": command, "commit": commit, "since": old.get("since", now), "tries": 0}
        if "running" in old:  # a Pixel deploy of an older commit runs now: this one follows it
            entry.update(running=old["running"], again=True)
        data[repo] = entry
        write_json(root / FILE, data)


def run_dir(root: Path, repo: str) -> Path:
    """Return where the Pixel deploy of `repo` runs: `<root>/phoneowed-<owner_name>`."""
    return root / (DIR_PREFIX + repo.replace("/", "_"))


def _worktree(repo: str, directory: Path) -> Path:
    """Return a detached worktree at origin's newest base commit, fetched now; NeedsYouError if git fails."""
    from .worktree import base_ref, git, repo_dir  # noqa: PLC0415 - worktree is heavy for the deploy's import

    checkout, wt = repo_dir(repo), directory / "wt"
    git(checkout, "fetch", "--quiet", "origin")
    if wt.exists():
        git(checkout, "worktree", "remove", "--force", str(wt), check=False)
        shutil.rmtree(wt, ignore_errors=True)
    git(checkout, "worktree", "prune", check=False)
    git(checkout, "worktree", "add", "--quiet", "--detach", "--force", str(wt), base_ref(checkout)[0])
    return wt


def _drop_worktree(repo: str, directory: Path) -> None:
    from .worktree import git, repo_dir  # noqa: PLC0415

    with contextlib.suppress(NeedsYouError):
        git(repo_dir(repo), "worktree", "remove", "--force", str(directory / "wt"), check=False)
    shutil.rmtree(directory / "wt", ignore_errors=True)


def _start(root: Path, repo: str, entry: dict[str, Any], now: float) -> bool:
    """Start the Pixel deploy of one entry; False when the repo has nothing to deploy any more (dropped)."""
    from . import deploy  # noqa: PLC0415 - deploy imports this module
    from .deployline import NoDeployLineError, command_of  # noqa: PLC0415

    directory = run_dir(root, repo)
    wt = _worktree(repo, directory)
    try:
        command = command_of(wt, repo)
    except NoDeployLineError:
        command = str(entry["command"])
    if is_none(command):
        return False
    (directory / DEPLOY_DIR / EXIT_FILE).unlink(missing_ok=True)
    deploy._start(directory.name, directory, wt, command)  # noqa: SLF001 - the one deploy launcher
    entry.update(running=now, tries=int(entry.get("tries", 0)) + 1, command=command)
    return True


def _finish(root: Path, repo: str, entry: dict[str, Any], data: dict[str, Any], now: float) -> bool:
    """Settle a running entry; True while it is still owed (running, or red and tried again later)."""
    record = read_json(run_dir(root, repo) / DEPLOY_DIR / EXIT_FILE)
    if not isinstance(record, dict):
        if now - float(entry["running"]) < WAIT:
            return True  # still running
        record = {"ok": False, "exit": None, "tail": "the Pixel deploy never reported"}
    entry.pop("running", None)
    _drop_worktree(repo, run_dir(root, repo))
    if record.get("ok") and entry.pop("again", None):  # a newer push came while it ran
        entry["tries"] = 0
        return True
    if record.get("ok"):
        log.info("phone owed: %s deployed to the Pixel", repo)
        return False
    tries = int(entry.get("tries", 0))
    if record.get("exit") != PHONE_EXIT and tries >= MAX_TRIES:
        log.warning("phone owed: %s gave up after %d red Pixel deploys: %s", repo, tries, record.get("tail"))
        tail = str(record.get("tail", ""))[-600:]
        data.setdefault("given_up", {})[repo] = {**entry, "tail": tail, "at": now}
        return False
    entry["after"] = now + BACKOFF * tries  # a red one, or the Pixel gone again: not every tick
    return True


def pay(root: Path, now: float) -> bool:
    """With the Pixel attached: settle finished Pixel deploys, start the owed ones; True when one started."""
    started = False
    with _lock:
        data = _read(root)
        before = json.dumps(data, sort_keys=True)
        for repo, entry in [(k, v) for k, v in data.items() if k != "given_up" and isinstance(v, dict)]:
            try:
                if "running" in entry and not _finish(root, repo, entry, data, now):
                    data.pop(repo, None)
                elif "running" not in entry and now >= float(entry.get("after", 0)):
                    if _start(root, repo, entry, now):
                        started = True
                    else:
                        data.pop(repo, None)
            except NeedsYouError as exc:  # git or systemd-run failed: a later tick tries again
                entry["after"] = now + BACKOFF
                log.warning("phone owed: %s not started: %s", repo, exc.text[:300])
        if json.dumps(data, sort_keys=True) != before:
            write_json(root / FILE, data)
    return started
