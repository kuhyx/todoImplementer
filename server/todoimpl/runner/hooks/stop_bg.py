"""Stop hook: a turn that ends over a live background shell job is told once to use `run_job`.

Backstop of `bash_bg.py`: a foreground Bash call that ran into the 40 s cap was moved to the background
by claude itself, and a model that then ends its turn idles ("Still running") with no stream line
until the job ends: a
stall. The hook blocks the stop once (`decision: block`); the model acts within seconds. The second stop
(`stop_hook_active`) passes. Fails open. Stdlib only; the board runs it as `python stop_bg.py`.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PROC = Path("/proc")  # the tests' seam
SHELLS = frozenset({"bash", "sh", "zsh", "dash"})
REASON = (
    "A job of yours still runs in the background. Stop it (kill it) and start it through the `run_job` tool "
    "(peer MCP server): it ends your turn and resumes you with the exit code and output tail. "
    "Never wait on it."
)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _children(pid: int) -> list[int]:
    found: list[int] = []
    for task in sorted((PROC / str(pid) / "task").glob("*")):
        found.extend(int(part) for part in _read(task / "children").split())
    return found


def claude_pid() -> int:
    """Return the claude process running this hook: the nearest ancestor that is no shell or python."""
    pid = os.getppid()
    while pid > 1:
        comm = _read(PROC / str(pid) / "comm")
        if comm not in SHELLS and not comm.startswith("python"):
            return pid
        stat = _read(PROC / str(pid) / "stat").rpartition(")")[2].split()
        if len(stat) < 2:  # noqa: PLR2004 - state, ppid
            break
        pid = int(stat[1])
    return 0


def has_job(root: int) -> bool:
    """Say whether a shell (a Bash tool job) runs below `root`, not counting this hook's own `sh`."""
    mine = {os.getpid(), os.getppid()}
    todo = _children(root) if root else []
    while todo:
        pid = todo.pop()
        if pid not in mine and _read(PROC / str(pid) / "comm") in SHELLS:
            return True
        todo.extend(_children(pid))
    return False


def verdict(data: dict[str, object]) -> dict[str, object] | None:
    """Return the block output when the first stop leaves a background job running."""
    if data.get("stop_hook_active"):
        return None
    if not has_job(claude_pid()):
        return None
    return {"decision": "block", "reason": REASON}


def main() -> int:
    """Read the hook input on stdin; print the block JSON when a job still runs."""
    try:
        out = verdict(json.load(sys.stdin))
        if out is not None:
            sys.stdout.write(json.dumps(out))
    except Exception:  # noqa: BLE001 - fail open: the turn ends
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
