#!/usr/bin/env python3
"""Claude Code hook: tell the board what a card's session does (`<run dir>/term.json`, DOCS-term.md).

Registered once in ~/.claude/settings.json for SessionStart, UserPromptSubmit, Stop, Notification and
SessionEnd. It exits at once without `TODOIMPL_RUN_DIR`, so kuhy's own sessions pay nothing. It prints
nothing, never blocks, and any error exits 0 (fail open). Standard library only: it runs in every session.

A `claude` the card's session starts (a live test) inherits `TODOIMPL_RUN_DIR`: its events are not the card's
(`own`). c37edd04-0 showed a deleted test session, "working" with nothing in its sheet, for 9 h (2026-12-23).

Only a SessionStart changes the card's session: the `claude` that handed off stays alive, and its events
are not the card's either (`stale`).
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
import time
from pathlib import Path
from typing import Any

FILE = "term.json"
DONE_KEY = "done_word_at"  # term/doneword.py KEY: kuhy typed "yes we are done"; the board closes the card
DONE = re.compile(r"^\W*yes\W+we(?:'re|\W+are)\W+done\W*$", re.IGNORECASE)  # term/doneword.py PHRASE

ENV_FILE = "term-env.sh"  # the build queue's env, for a session opened before `term/host.py` gave it one
SOCKET = "todoimpl"  # term/host.py SOCKET: the tmux server every card's session runs under
TIMER = "timer"  # term/status.py TIMER: a reminder or cron job of the session's own
STARTUP = 30.0  # term/status.py STARTUP: a session this old with no transcript has lost it


def above(pid: int, proc: Path = Path("/proc")) -> list[tuple[int, str]]:
    """Return the process `pid` and all above it as (pid, name), nearest first."""
    out: list[tuple[int, str]] = []
    while pid > 1:
        try:
            head, _, tail = (proc / str(pid) / "stat").read_text(encoding="utf-8").rpartition(")")
            out.append((pid, head.partition("(")[2]))
            pid = int(tail.split()[1])
        except OSError, ValueError, IndexError:
            break
    return out


def own(chain: list[tuple[int, str]], tmux: str | None) -> bool:
    """Say whether the hook's `claude` is the card's session, not one that a session of the card started.

    `chain`: the processes above the hook; `tmux`: its $TMUX (`<socket>,<server pid>,<session>`). The card's
    `claude` has no other above it. One started detached has none either, but left the card's tmux server;
    one in a tmux of its own names another socket.
    """
    if sum(name == "claude" for _, name in chain) > 1:
        return False
    if not tmux or not chain:
        return True
    socket, _, rest = tmux.partition(",")
    server = rest.partition(",")[0]
    return Path(socket).name == SOCKET and server in {str(pid) for pid, _ in chain}


def stale(data: dict[str, Any], event: dict[str, Any], now: float) -> bool:
    """Say whether the event is of another session than the card's, which only a SessionStart changes.

    The `claude` that handed off stays alive: its idle notification, 60 s on, put the card back on its
    settled transcript, "says done" while the new session worked (ba5c3ff1-0, 2026-12-24). The one way
    round: the card's transcript is gone (a test session's, deleted) and the event's is there. A new
    session's may not be written yet, hence `STARTUP`.
    """
    sid, current = event.get("session_id"), data.get("session_id")
    if event.get("hook_event_name") == "SessionStart" or not sid or not current or sid == current:
        return False
    lost = (
        now - float(data.get("started_at") or 0) > STARTUP
        and not Path(str(data.get("transcript"))).is_file()
        and Path(str(event.get("transcript_path"))).is_file()
    )
    return not lost


def background(event: dict[str, Any]) -> list[str] | None:
    """Return the type of each task a Stop event says still runs (`shell`, `subagent`, `TIMER`...).

    None when the event does not say: a Claude Code without `background_tasks`.
    """
    tasks = event.get("background_tasks")
    if not isinstance(tasks, list):
        return None
    types = [str(task.get("type")) for task in tasks if isinstance(task, dict)]
    return types + [TIMER] * len(event.get("session_crons") or [])


def update(data: dict[str, Any], event: dict[str, Any], now: float) -> dict[str, Any]:
    """Return `data` with one hook event folded in."""
    if stale(data, event, now):
        return data
    kind = event.get("hook_event_name")
    if kind == "SessionStart":  # every in-place 150k handoff starts a new session id here
        data.update(
            session_id=event.get("session_id"), transcript=event.get("transcript_path"),
            source=event.get("source"), started_at=now, cwd=event.get("cwd"),
        )  # fmt: skip
        data.pop("ended_at", None)
        data.pop("background", None)
    elif kind == "UserPromptSubmit":
        data.update(prompt_at=now)
        data.pop("notification", None)
        prompt = event.get("prompt")
        if isinstance(prompt, str) and DONE.match(prompt.strip()):
            data[DONE_KEY] = now
        else:
            data.pop(DONE_KEY, None)
    elif kind == "Stop":
        data.update(stop_at=now, last_message=str(event.get("last_assistant_message") or "")[-4000:])
        data["background"] = background(event)
    elif kind == "Notification":
        message = str(event.get("message") or "")[:500]
        data["notification"] = {"type": event.get("notification_type"), "message": message, "at": now}
    elif kind == "SessionEnd":
        data.update(ended_at=now, end_reason=event.get("reason"))
    if event.get("session_id") and event.get("transcript_path"):  # the card's session, or none was known
        data.update(session_id=event.get("session_id"), transcript=event.get("transcript_path"))
    return data


def backfill(run_dir: Path, event: dict[str, Any]) -> None:
    """Give a session opened before 2026-12-23 the env of a board turn (`buildlock.turn_env`).

    Its shell starts each next `claude` (a 150k handoff) in the env the session was opened with, so
    `host.card_env` never reaches it. Claude Code sources `CLAUDE_ENV_FILE` before each Bash command.
    """
    target, source = os.environ.get("CLAUDE_ENV_FILE"), run_dir / ENV_FILE
    if event.get("hook_event_name") != "SessionStart" or not target or "TODOIMPL_BUILD_CARD" in os.environ:
        return
    if source.is_file():
        with Path(target).open("a", encoding="utf-8") as out:
            out.write(f". {shlex.quote(str(source))}\n")


def main() -> int:
    """Fold the hook event on stdin into `$TODOIMPL_RUN_DIR/term.json`."""
    run_dir = os.environ.get("TODOIMPL_RUN_DIR")
    if not run_dir:
        return 0
    try:
        event = json.load(sys.stdin)
        if not own(above(os.getppid()), os.environ.get("TMUX")):
            return 0
        backfill(Path(run_dir), event)
        path = Path(run_dir) / FILE
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError, ValueError:
            data = {}
        data = data if isinstance(data, dict) else {}
        before = dict(data)
        if update(data, event, time.time()) == before:
            return 0  # no write: it could land over a SessionStart's that came since the read
        tmp = path.with_name(f".{FILE}.{os.getpid()}")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(path)
    except Exception:  # noqa: BLE001 - a status hook never breaks the session
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
