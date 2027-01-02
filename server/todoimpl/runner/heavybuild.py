"""Heavy builds become tickets (T2424).

kuhy, 2026-11-21: "if we get a heavy build optimize the hell out of it". A build that holds a build slot for
over `LIMIT` s is heavy: three slots only help while builds are short. The hold ceiling files each such ticket
once into the contract report `<error state>/app-errors/heavy-builds.json`, against the repo it ran in, else the
one of the card that ran it (its run dir's state.json). The errors loop turns each record into a part of that repo's card
(DOCS-errors-stalls.md): make this build finish under 60 s.

Only a build that would take over `LIMIT` s with the PC to itself is its repo's problem (kuhy, 2026-12-24;
`contention.py`). One that was only slow because other work took the CPU, the memory or the disk counts in the
board's own record, one for all repos (`errors/overload.py`). Every build over `LIMIT` s, of both sorts, is a line in
`<run root>/LOG`.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from todoimpl import atomic
from todoimpl.board import repos
from todoimpl.errors import overload as full
from todoimpl.errors.sources import state_base
from todoimpl.runner.files import read_json
from todoimpl.sessions import origin

if TYPE_CHECKING:
    from .buildticket import Ticket
    from .contention import Meter

LIMIT = 60.0  # s a build may hold a slot before it is heavy
FILE = "heavy-builds.json"
KIND = "perf.heavybuild"
MESSAGE = "a build held a build slot for over 60 s ({what}); make it finish under 60 s"
STEPS = frozenset({"run", "exec"})  # `uv run pytest`, `pnpm exec vitest`: the step is the next word
CHILDREN = "children"
OTHERS = 1.0  # s that other work must cost a build before the full PC is to blame
LOG = "heavy-builds.jsonl"  # under the run root: one line per build that held a slot for over LIMIT s
NOT_APP = re.compile(r"[^a-z0-9_-]+")


def signature(command: str) -> str:
    """Return `heavy-<tool>-<step>`: the word after `run`/`exec`, else the first plain word or a flag."""
    words = command.split()
    tool = words[0].rsplit("/", 1)[-1] if words else "build"
    plain = [w for w in words[1:] if not w.startswith("-") and "/" not in w and "=" not in w]
    at = next((i for i, w in enumerate(plain[:-1]) if w in STEPS), None)
    if at is not None:
        plain = plain[at + 1 :]
    flags = [w.lstrip("-") for w in words[1:] if w.startswith("--") and "=" not in w]
    step = plain[0] if plain else (flags[-1] if flags else "")
    return "-".join(p for p in ("heavy", tool, step) if p)


def repo_of(root: Path, card: str) -> str | None:
    """Return the repo of a card's run dir (`<root>/<card>` or a child's `<root>/<id8>-0/children/<card>`)."""
    if card == "?":
        return None
    for run in (root / card, root / f"{card.split('-', 1)[0]}-0" / CHILDREN / card):
        data = read_json(run / "state.json")
        if isinstance(data, dict) and isinstance(data.get("repo"), str) and "/" in data["repo"]:
            return str(data["repo"])
    return None


def git(cwd: Path, *args: str) -> str | None:
    """Return what a git command in `cwd` prints, None when it fails."""
    argv = ["git", "-C", str(cwd), *args]
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=origin.GIT_TIMEOUT, check=False)
    except OSError, subprocess.TimeoutExpired:
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def repo_in(cwd: Path) -> str | None:
    """Return the repo of the checkout a build runs in, None outside one or when the board has no clone of it.

    A card builds other repos too: phone-focus-mode's 65 s APK was filed against foss-messenger-client (fa853f1d).
    A repo that lives on this PC only has no origin: it is `kuhyx/<folder of its clone>`, from a worktree too. Their
    builds were all filed against the repo of the card, design-gallery (ee631500).
    """
    url = git(cwd, "remote", "get-url", "origin")
    if url is not None:
        repo = origin.github_repo(url)
        return repo if repo is not None and origin.has_clone(repo) else None
    shared = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if shared is None:
        return None
    clone = Path(shared).parent
    repo = f"{repos.OWNER}/{clone.name}"
    return repo if (clone / ".git").exists() and repos.repo_path(repo) == clone else None


def held_for(ticket: Ticket, now: float) -> float:
    """Return how long the ticket has held its slot (0 when its time does not parse)."""
    try:
        return now - time.mktime(time.strptime(ticket.since, "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        return 0.0


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).isoformat(timespec="seconds")


def _count(app: str, repo: str, sig: str, now: float, new: dict[str, str]) -> None:
    """Count one more run in the report's record of (app, signature); `new` is its kind, message and detail."""
    path = state_base() / "app-errors" / FILE
    data = read_json(path)
    errors: list[dict[str, Any]] = data.get("errors", []) if isinstance(data, dict) else []
    record = next((e for e in errors if e.get("app") == app and e.get("signature") == sig), None)
    if record is None:
        record = {"app": app, "repo": repo, "signature": sig, "kind": new["kind"], "count": 0, "build": 0,
                  "message": new["message"], "first_seen": _iso(now)}  # fmt: skip
        errors.append(record)
    record.update(count=int(record["count"]) + 1, last_seen=_iso(now), detail=new["detail"], open=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic.write_text(path, json.dumps({"version": 1, "errors": errors}, indent=2) + "\n")


def _app(repo: str) -> str:
    return NOT_APP.sub("-", repo.rsplit("/", 1)[-1].lower()).strip("-") or "repo"


def file(ticket: Ticket, repo: str, now: float, meter: Meter | None = None) -> None:
    """Count one more heavy run of this build in the report (a new record for a new repo and step)."""
    measured = f" ({meter.text()})" if meter is not None else ""
    detail = f"card {ticket.card} held a slot {held_for(ticket, now):.0f} s{measured}: {ticket.command}"
    new = {"kind": KIND, "message": MESSAGE.format(what=ticket.command), "detail": detail}
    _count(_app(repo), repo, signature(ticket.command), now, new)


def overload(ticket: Ticket, repo: str, now: float, meter: Meter) -> None:
    """Count a build that was slow only because the PC was full: one record of the board for all repos."""
    detail = f"last: {repo}, card {ticket.card}, {meter.wall:.0f} s ({meter.text()}): {ticket.command}"
    new = {"kind": full.KIND, "message": full.MESSAGE, "detail": detail}
    _count(full.APP, full.BOARD, full.SIGNATURE, now, new)


def own_fault(meter: Meter) -> bool:
    """Say whether a build over LIMIT s is slow by itself, not through other work on the PC.

    One of 60.1 s that needs 60.0 s with the PC to itself lost nothing to others: a PC with no other work would
    not help it (kuhyx/tutor, 2027-01-02: 373 s of its own CPU time, load 5, and the PC got the blame).
    """
    return meter.alone >= LIMIT or meter.wall - meter.alone < OTHERS


def note(root: Path, ticket: Ticket, repo: str | None, meter: Meter) -> None:
    """Write the line of a build that ended after more than LIMIT s to `<run root>/LOG`."""
    verdict = "slow" if own_fault(meter) else "overload"
    line = {
        "at": _iso(meter.last), "card": ticket.card, "repo": repo, "verdict": verdict,
        "wall_s": round(meter.wall, 1), "alone_s": round(meter.alone, 1), "cpu_s": round(meter.cpu, 1),
        "waited_s": round(meter.waited, 1), "stalled_s": round(meter.stalled, 1),
        "disk_s": round(meter.disk, 1), "unknown_s": round(meter.unknown, 1),
        "throttled": None if meter.throttled is None else round(meter.throttled, 3),
        "load": None if meter.load is None else round(meter.load, 1), "command": ticket.command,
    }  # fmt: skip
    with (root / LOG).open("a", encoding="utf-8") as out:
        out.write(json.dumps(line) + "\n")
