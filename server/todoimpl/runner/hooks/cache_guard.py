"""PreToolUse hook on `Bash`: a session never deletes a cache every repo on the machine shares (T2673).

Live (2026-12-05 14:36): a0aa663f-17's free session (tutor) ran `rm -rf build .dart_tool
~/.pub-cache/hosted/pub.dev ~/.cache/flutter && fvm flutter pub get` to clear a stale build. That wiped
the packages of every Flutter repo; tunedeck's deploy (a0aa663f-5) then failed 'Error when reading
../../.pub-cache/hosted/pub.dev/audio_service-0.18.19/...' on each Retry. A deny rule matches a command's
first words only, so it could not see the path. pi turns get the same pattern from `pi/guard.ts` (a test
keeps them equal). Stdlib only; the board runs it as `python cache_guard.py`. Fails open.
"""

from __future__ import annotations

import json
import re
import sys

# `rm` of a shared cache under the home directory, or a whole-cache clean; `pi/guard.ts` holds the same text.
SHARED_CACHE = re.compile(
    r"(?:^|[\s;&|(])rm\s[^;&|]*(?:~|\$HOME|\$\{HOME\}|/home/[^/\s]+)/"
    r"(?:\.pub-cache|\.cache/flutter|\.cache/pip|\.gradle|\.m2|\.npm|\.cargo|\.fvm|fvm|\.local/share/pnpm)"
    r"(?=[/\s'\"]|$)|\bpub\s+cache\s+clean\b"
)
REASON = (
    "Refused: this deletes a cache that every repo on kuhy's machine shares (pub, Flutter, Gradle, Maven, "
    "npm, cargo, pip, pnpm, fvm), and other builds read it right now. Delete only paths inside your worktree "
    "(build/, .dart_tool/, node_modules/). If the shared cache itself is broken, say so in your answer and "
    "name the path; for a clean fetch of your own, point the tool at a cache in the worktree "
    "(e.g. PUB_CACHE=$PWD/.pub-cache, GRADLE_USER_HOME=$PWD/.gradle-home)."
)


def hits(command: str) -> bool:
    """Say whether a shell command deletes a shared cache."""
    return SHARED_CACHE.search(command) is not None


def verdict(data: dict[str, object]) -> dict[str, object] | None:
    """Return the deny output for a Bash call that deletes a shared cache, None for anything else."""
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict) or not hits(str(tool_input.get("command", ""))):
        return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON,
        }
    }


def main() -> int:
    """Read the hook input on stdin; print the deny JSON for a call that deletes a shared cache."""
    try:
        out = verdict(json.load(sys.stdin))
        if out is not None:
            sys.stdout.write(json.dumps(out))
    except Exception:  # noqa: BLE001 - fail open: the call runs
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
