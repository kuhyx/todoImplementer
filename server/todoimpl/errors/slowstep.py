"""A repo's own gate or test step that the no-limit tick cut at 60 s becomes a ticket in that repo (T2437)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from todoimpl import atomic
from todoimpl.errors.sources import state_base
from todoimpl.runner import heavybuild
from todoimpl.runner.files import read_json

FILE = "slow-steps.json"
KIND = "perf.slowstep"
PREFIX = "slow-"
MESSAGE = "a gate step ran over 60 s with no activity ({what}); make it finish under 60 s"


def is_slow(key: str) -> bool:
    """Say whether an errors-loop key (`<app>:<signature>`) is a slow step: it starts first."""
    return key.partition(":")[2].startswith(PREFIX)


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).isoformat(timespec="seconds")


def file(repo: str, step: str, detail: str, now: float) -> None:
    """Write/update the record in state_base() / "app-errors" / FILE.

    Copies heavybuild.file exactly: app = repo name lower-cased and sanitised
    with NOT_APP regex, signature = f"slow-{step}", kind, count, build: 0,
    message, first_seen, then count+1, last_seen, detail, open: True; atomic write.
    """
    path = state_base() / "app-errors" / FILE
    data = read_json(path)
    errors: list[dict[str, Any]] = data.get("errors", []) if isinstance(data, dict) else []
    app = heavybuild.NOT_APP.sub("-", repo.rsplit("/", 1)[-1].lower()).strip("-") or "repo"
    sig = f"{PREFIX}{step}"
    record = next((e for e in errors if e.get("app") == app and e.get("signature") == sig), None)
    if record is None:
        record = {
            "app": app,
            "repo": repo,
            "signature": sig,
            "kind": KIND,
            "count": 0,
            "build": 0,
            "message": MESSAGE.format(what=step),
            "first_seen": _iso(now),
        }
        errors.append(record)
    record.update(
        count=int(record.get("count", 0)) + 1,
        last_seen=_iso(now),
        detail=detail,
        open=True,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic.write_text(path, json.dumps({"version": 1, "errors": errors}, indent=2) + "\n")
