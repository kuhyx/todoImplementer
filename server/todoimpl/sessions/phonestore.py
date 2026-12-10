"""The sessions a phone or page turn started or sent to: `<run root>/sessions-phone.json` (DOCS-sessions.md).

The run root is `$TODOIMPL_HOME` or `~/.cache/todoImplementer`, so a sandbox board keeps its own file. One row
per session id: where the last turn came from (`phone` or `web`), the unit and files it runs as (`run_dir`,
`stem`, `unit`), how it stands (`running`, `ended`, `failed` with its `reason`, `stopped`), when it started and
ended, and `seen`: kuhy opened the transcript (or marked the row, or pressed stop) since it ended. A row that
ended unseen is "waiting for you". A `new` session also keeps its cwd, model and first prompt, so its row shows
before Claude has written a transcript. Written durably (`atomic.write_text`) under one lock; a missing or torn
file reads as no rows.

`settle` finds turns that ended: the turn host's exit record (`<stem>.exit.json`) is the answer, and the
stream's last `result` event says whether it failed ("Prompt is too long"). A turn whose host and unit are gone
without an exit record failed as well.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import threading
import time
from pathlib import Path
from typing import Any, Final

from todoimpl import atomic
from todoimpl.board.state import run_root
from todoimpl.runner import launch, orphans
from todoimpl.runner.files import EXIT_SUFFIX, STREAM_SUFFIX, read_json, sibling
from todoimpl.runner.turnhost import ERR_SUFFIX

FILE: Final = "sessions-phone.json"
RUNNING, ENDED, FAILED, STOPPED = "running", "ended", "failed", "stopped"
STATES: Final = (RUNNING, ENDED, FAILED, STOPPED)
START_GRACE: Final = (
    30.0  # seconds a just-launched turn counts as running before its host has recorded itself
)
TAIL: Final = 256 * 1024  # how much of a stream's end is read for its result event
REASON_CHARS: Final = 300
LOCK = threading.RLock()
# Who asks: the relay sets `phone` around a routed request (relay/bridge.py), anything else is the page.
VIA: contextvars.ContextVar[str] = contextvars.ContextVar("todoimpl_session_origin", default="web")


def path() -> Path:
    """Return the store file under the run root."""
    return run_root() / FILE


def load() -> dict[str, dict[str, Any]]:
    """Return every well-formed row by session id; a missing or broken file is no rows."""
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    rows = data.get("sessions") if isinstance(data, dict) else None
    if not isinstance(rows, dict):
        return {}
    return {
        str(sid): row
        for sid, row in rows.items()
        if isinstance(row, dict)
        and row.get("state") in STATES
        and isinstance(row.get("started"), int | float)
    }


def save(rows: dict[str, dict[str, Any]]) -> None:
    """Replace the store with `rows`, durably."""
    atomic.write_text(path(), json.dumps({"sessions": rows}, indent=1, sort_keys=True) + "\n")


def put(session_id: str, row: dict[str, Any]) -> None:
    """Write one row (replacing the old one)."""
    with LOCK:
        rows = load()
        rows[session_id] = row
        save(rows)


def mark_seen(session_ids: list[str] | tuple[str, ...]) -> None:
    """Note that kuhy looked at these sessions: an ended turn no longer waits for him."""
    with LOCK:
        rows = load()
        changed = [sid for sid in session_ids if sid in rows and not rows[sid].get("seen")]
        for sid in changed:
            rows[sid]["seen"] = True
        if changed:
            save(rows)


def waiting(row: dict[str, Any] | None) -> bool:
    """Say whether a row's turn ended and kuhy has not looked since."""
    return row is not None and row.get("state") != RUNNING and not row.get("seen")


def turn(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return the contract's `turn` object of a row (None without one)."""
    if row is None:
        return None
    return {
        "state": row["state"],
        "reason": row.get("reason"),
        "origin": "phone" if row.get("origin") == "phone" else "web",
        "started": float(row["started"]),
        "ended": float(row["ended"]) if isinstance(row.get("ended"), int | float) else None,
    }


def running_count(rows: dict[str, dict[str, Any]]) -> int:
    """Return how many phone or page turns run now."""
    return sum(1 for row in rows.values() if row.get("state") == RUNNING)


def settle(now: float | None = None) -> dict[str, dict[str, Any]]:
    """Settle every running row whose turn has ended; return all rows (written back when one changed)."""
    now = time.time() if now is None else now
    with LOCK:
        rows = load()
        changed = False
        for row in rows.values():
            if row.get("state") != RUNNING:
                continue
            outcome = _outcome(row, now)
            if outcome is not None:
                state, reason, ended = outcome
                row.update(state=state, reason=reason, ended=ended, seen=False)
                changed = True
        if changed:
            save(rows)
        return rows


def _outcome(row: dict[str, Any], now: float) -> tuple[str, str | None, float] | None:
    """Return (state, reason, ended) of a turn that is over, None while it runs."""
    run_dir, stem = Path(str(row.get("run_dir") or "")), str(row.get("stem") or "")
    if not stem:
        return FAILED, "the turn left no record", now
    done = read_json(sibling(run_dir, stem, EXIT_SUFFIX))
    if isinstance(done, dict):
        ended = done.get("ended")
        return (
            *_verdict(run_dir, stem, done),
            float(ended) if isinstance(ended, int | float) else now,
        )
    if now - float(row["started"]) < START_GRACE:
        return None
    rec = orphans.read(run_dir)
    if rec is None or rec.stem != stem:
        return FAILED, "the turn was lost", now
    unit = row.get("unit")
    alive = (
        launch.unit_active(unit)
        if isinstance(unit, str) and unit
        else orphans.alive(rec.host_pid, rec.host_start)
    )
    return None if alive else (FAILED, "the turn stopped without a result", now)


def _verdict(run_dir: Path, stem: str, done: dict[str, Any]) -> tuple[str, str | None]:
    """Return (ended or failed, reason) from the exit record and the stream's last result event."""
    result = last_result(sibling(run_dir, stem, STREAM_SUFFIX))
    if result is not None and result.get("is_error"):
        text = result.get("result") or result.get("subtype") or "the turn ended in an error"
        return FAILED, str(text).strip()[:REASON_CHARS]
    code = done.get("code")
    if code == 0 or (result is not None and code is None):
        return ENDED, None
    if isinstance(done.get("error"), str) and done["error"]:
        return FAILED, done["error"][:REASON_CHARS]
    return FAILED, _stderr_tail(run_dir, stem) or f"claude exited with {code}"


def last_result(stream: Path) -> dict[str, Any] | None:
    """Return the last `{"type": "result"}` event of a stream file, None when it has none."""
    try:
        with stream.open("rb") as handle:
            size = handle.seek(0, 2)
            handle.seek(max(size - TAIL, 0))
            tail = handle.read()
    except OSError:
        return None
    for line in reversed(tail.splitlines()):
        if b'"type":"result"' not in line and b'"type": "result"' not in line:
            continue
        with contextlib.suppress(ValueError):
            event = json.loads(line)
            if isinstance(event, dict) and event.get("type") == "result":
                return event
    return None


def _stderr_tail(run_dir: Path, stem: str) -> str:
    """Return the last non-empty line claude wrote to stderr."""
    try:
        lines = sibling(run_dir, stem, ERR_SUFFIX).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    found = next((line.strip() for line in reversed(lines) if line.strip()), "")
    return found[:REASON_CHARS]
