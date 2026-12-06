"""PreToolUse hook on `Bash`: a session never deletes a cache every repo on the machine shares (T2673).

Live (2026-12-05 14:36): a0aa663f-17's free session (tutor) ran `rm -rf build .dart_tool
~/.pub-cache/hosted/pub.dev ~/.cache/flutter && fvm flutter pub get` to clear a stale build. That wiped
the packages of every Flutter repo; tunedeck's deploy (a0aa663f-5) then failed 'Error when reading
../../.pub-cache/hosted/pub.dev/audio_service-0.18.19/...' on each Retry. A deny rule matches a command's
first words only, so it could not see the path. pi turns get the same pattern from `pi/guard.ts` (a test
keeps them equal). Stdlib only; the board runs it as `python cache_guard.py`. Fails open.

It also refuses `git config user.name|user.email <value>` (T2675): 04ad52f9-82's free session ran
`git config user.email "test@example.com" && git config user.name "Test User"` in its worktree on 2026-11-30,
a worktree shares `.git/config` with kuhy's checkout, and 44 commits of ~/src/todoImplementer went to origin
as "Test User" until 2026-12-06.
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

# `git config` that sets an identity: a worktree writes it into kuhy's checkout's .git/config (T2675).
GIT_IDENTITY = re.compile(
    r"\bgit\b[^;&|\n]*\sconfig\s[^;&|\n]*\buser\.(?:name|email)\s+(?!\d*[<>])[^\s;&|<>)]"
)
IDENTITY_REASON = (
    "Refused: `git config user.name/user.email` in a worktree writes kuhy's checkout's .git/config (worktrees "
    "share it), so every later commit there would carry that author. Commits take kuhy's own identity as they "
    "are; if a scratch repo needs one, pass it per command: git -c user.name=... -c user.email=... commit."
)


def hits(command: str) -> bool:
    """Say whether a shell command deletes a shared cache."""
    return SHARED_CACHE.search(command) is not None


def refusal(command: str) -> str | None:
    """Return why a shell command is refused (a shared cache deleted, a git identity set), None to let it run."""
    if hits(command):
        return REASON
    return IDENTITY_REASON if GIT_IDENTITY.search(command) else None


def verdict(data: dict[str, object]) -> dict[str, object] | None:
    """Return the deny output for a refused Bash call, None for anything else."""
    tool_input = data.get("tool_input")
    why = refusal(str(tool_input.get("command", ""))) if isinstance(tool_input, dict) else None
    if why is None:
        return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": why,
        }
    }


def main() -> int:
    """Read the hook input on stdin; print the deny JSON for a refused call."""
    try:
        out = verdict(json.load(sys.stdin))
        if out is not None:
            sys.stdout.write(json.dumps(out))
    except Exception:  # noqa: BLE001 - fail open: the call runs
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
