#!/usr/bin/env python3
"""Claude Code hook: tell the board what a card's session does (`<run dir>/term.json`, DOCS-term.md).

Registered once in ~/.claude/settings.json for SessionStart, UserPromptSubmit, Stop, Notification and
SessionEnd. It exits at once without `TODOIMPL_RUN_DIR`, so kuhy's own sessions pay nothing. It prints
nothing, never blocks, and any error exits 0 (fail open). Standard library only: it runs in every session.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

FILE = "term.json"
DONE_KEY = "done_word_at"  # term/doneword.py KEY: kuhy typed "yes we are done"; the board closes the card
DONE = re.compile(r"^\W*yes\W+we(?:'re|\W+are)\W+done\W*$", re.IGNORECASE)  # term/doneword.py PHRASE


def update(data: dict[str, Any], event: dict[str, Any], now: float) -> dict[str, Any]:
    """Return `data` with one hook event folded in."""
    kind = event.get("hook_event_name")
    if kind == "SessionStart":  # every in-place 150k handoff starts a new session id here
        data.update(
            session_id=event.get("session_id"), transcript=event.get("transcript_path"),
            source=event.get("source"), started_at=now, cwd=event.get("cwd"),
        )  # fmt: skip
        data.pop("ended_at", None)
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
    elif kind == "Notification":
        message = str(event.get("message") or "")[:500]
        data["notification"] = {"type": event.get("notification_type"), "message": message, "at": now}
    elif kind == "SessionEnd":
        data.update(ended_at=now, end_reason=event.get("reason"))
    if event.get("session_id") and kind != "SessionStart":
        data.setdefault("session_id", event.get("session_id"))
        data.setdefault("transcript", event.get("transcript_path"))
    return data


def main() -> int:
    """Fold the hook event on stdin into `$TODOIMPL_RUN_DIR/term.json`."""
    run_dir = os.environ.get("TODOIMPL_RUN_DIR")
    if not run_dir:
        return 0
    try:
        event = json.load(sys.stdin)
        path = Path(run_dir) / FILE
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError, ValueError:
            data = {}
        data = update(data if isinstance(data, dict) else {}, event, time.time())
        tmp = path.with_name(f".{FILE}.{os.getpid()}")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(path)
    except Exception:  # noqa: BLE001 - a status hook never breaks the session
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
