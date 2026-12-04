"""PreToolUse hook on `Bash`: `run_in_background` and waits are denied; `run_job` runs them (fails open).

A session that backgrounds a job and ends its turn idles with a live claude until the job's notification,
and the board's 60 s stall rule sees a quiet card (stall-job-python3, 2026-12-04).
`run_job` runs the job outside the
session, ends the turn and resumes it with the result, so no live turn waits. Every other Bash call passes
unchanged. Stdlib only; the board runs it as `python bash_bg.py`.

A call that waits (`sleep`, `tail --pid`, `inotifywait`; the deny rules of waitdeny.py) is denied here
with a reason that names the wait: claude's own deny text names no part, so a session read a refused
`Xvfb :99 & sleep 2 && ...` as "launching Xvfb refused by the sandbox" (T2652, ab42e0a7-0).
"""

from __future__ import annotations

import json
import re
import sys

REASON = (
    "A session never runs a job in its own background: start it with the `run_job` tool (peer MCP server), "
    "which ends your turn and resumes you with the exit code and output tail."
)
# Same as waitdeny.WAIT_COMMAND (a test keeps them equal); this script imports nothing of the board.
WAIT_COMMAND = re.compile(r"(?:^|[\s;&|(])(?:sleep\s|tail\s+--pid|inotifywait\b)")
WAIT_REASON = (
    "Refused only because this command waits (`sleep`, `tail --pid` or `inotifywait`); nothing else in it "
    "was refused, and no sandbox blocked it. Drop the wait and run the rest: start a service in one call "
    "(e.g. `systemd-run --user --unit=NAME CMD`, or `CMD >log 2>&1 &`) and check it is up in your NEXT call; "
    "run a long job with the `run_job` tool."
)


def _deny(reason: str) -> dict[str, object]:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def verdict(data: dict[str, object]) -> dict[str, object] | None:
    """Return the deny output for a background or waiting Bash call, None for anything else."""
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    if tool_input.get("run_in_background") is True:
        return _deny(REASON)
    if WAIT_COMMAND.search(str(tool_input.get("command", ""))):
        return _deny(WAIT_REASON)
    return None


def main() -> int:
    """Read the hook input on stdin; print the deny JSON for a background or waiting call."""
    try:
        out = verdict(json.load(sys.stdin))
        if out is not None:
            sys.stdout.write(json.dumps(out))
    except Exception:  # noqa: BLE001 - fail open: the call runs
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
