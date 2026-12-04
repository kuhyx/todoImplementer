"""PreToolUse hook on `Bash`: `run_in_background` is denied, the session uses `run_job` (fails open).

A session that backgrounds a job and ends its turn idles with a live claude until the job's notification,
and the board's 60 s stall rule sees a quiet card (stall-job-python3, 2026-12-04).
`run_job` runs the job outside the
session, ends the turn and resumes it with the result, so no live turn waits. Every other Bash call passes
unchanged. Stdlib only; the board runs it as `python bash_bg.py`.
"""

from __future__ import annotations

import json
import sys

REASON = (
    "A session never runs a job in its own background: start it with the `run_job` tool (peer MCP server), "
    "which ends your turn and resumes you with the exit code and output tail."
)


def verdict(data: dict[str, object]) -> dict[str, object] | None:
    """Return the deny output for a background Bash call, None for anything else."""
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict) or tool_input.get("run_in_background") is not True:
        return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON,
        }
    }


def main() -> int:
    """Read the hook input on stdin; print the deny JSON for a background call."""
    try:
        out = verdict(json.load(sys.stdin))
        if out is not None:
            sys.stdout.write(json.dumps(out))
    except Exception:  # noqa: BLE001 - fail open: the call runs
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
