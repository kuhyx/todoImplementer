"""May a cheap turn use the free models? Public repo (`free-llm-check-dir`) and a gateway that answers.

Free providers log prompts, so `claude-free` itself refuses non-public repos; the server asks first so the
manager prompt never promises what the worker cannot do. Every failure is a plain "no": the manager then
does the work itself. Env: `TODOIMPL_FREE_GATEWAY` (default OmniRoute on 127.0.0.1:20128).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import piturn

GATEWAY = "http://127.0.0.1:20128"
CHECK_TIMEOUT = 20.0  # a cold `gh repo view` inside free-llm-check-dir may take up to 15 s
PROBE_TIMEOUT = 2.0
WORKER = "claude-free"
CHECKER = "free-llm-check-dir"
_KEY_REL = Path(".config") / "omniroute" / "api_key"


@dataclass(frozen=True)
class Verdict:
    """`allowed` = free models may do the edits; `why` names the first blocker otherwise."""

    allowed: bool
    why: str = ""
    detail: str = ""  # the exact probe error behind a dead gateway, for the free-issue log
    unreachable: bool = False  # nothing answered at all (refused, timed out): the gateway may come back


def _public(checker: str, worktree: Path) -> bool:
    try:
        done = subprocess.run(  # noqa: S603 - fixed tool, one path argument, no shell
            [checker, str(worktree)], capture_output=True, timeout=CHECK_TIMEOUT, check=False
        )
    except OSError, subprocess.SubprocessError:
        return False
    return done.returncode == 0


def base_url() -> str:
    """Return the gateway's base URL: `$TODOIMPL_FREE_GATEWAY` or the local OmniRoute."""
    return os.environ.get("TODOIMPL_FREE_GATEWAY") or GATEWAY


def _gateway_error(key: str) -> tuple[str, bool] | None:
    """Probe the gateway; None when it answers, else (the exact error text, whether nothing answered)."""
    base = base_url()
    request = urllib.request.Request(  # noqa: S310 - loopback gateway URL
        f"{base}/v1/models", headers={"Authorization": f"Bearer {key}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=PROBE_TIMEOUT):  # noqa: S310
            return None
    except urllib.error.HTTPError as exc:
        return f"gateway probe: HTTP {exc.code} from {base}/v1/models", False
    except OSError as exc:  # URLError, timeouts and refused connections are all OSErrors
        return f"gateway probe: {type(exc).__name__}: {exc}"[:500], True


def _key() -> str:
    try:
        return (Path.home() / _KEY_REL).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def worker() -> str | None:
    """Return `claude-free`'s path: `$TODOIMPL_FREE_CLAUDE`, on PATH or in ~/.local/bin; None if absent.

    Live 2026-11-29: `claude-free` was uninstalled, the gateway still answered, and every free turn died at
    once on `execvp ... No such file or directory` (crash retries, a stuck umbrella). No harness = no route.
    """
    if found := os.environ.get("TODOIMPL_FREE_CLAUDE") or shutil.which(WORKER):
        return found
    local = Path.home() / ".local" / "bin" / WORKER
    return str(local) if os.access(local, os.X_OK) else None


def harness() -> list[str] | None:
    """Return the argv prefix of a free turn: `claude-free`, else pi behind `piturn.py`; None if neither.

    Both take the same Claude argv (`-p`, `--output-format`, `--resume`, ...) and speak Claude's stream back,
    so the board's free route and the umbrella's freeworker run either unchanged (T2624).
    """
    if (found := worker()) is not None:
        return [found]
    if os.environ.get("TODOIMPL_FREE_NO_PI") or piturn.find_pi() is None:
        return None
    return [sys.executable, str(Path(piturn.__file__).resolve())]


def harness_name() -> str:
    """Name the free harness for the feed: `claude-free`, `pi` or `no free harness`."""
    found = harness()
    return "no free harness" if found is None else WORKER if len(found) == 1 else "pi"


def check_gateway() -> bool:
    """Say whether the gateway answers with the key on disk (the `free` route's cached probe)."""
    return bool(key := _key()) and _gateway_error(key) is None


def check(worktree: Path) -> Verdict:
    """Return whether the free models are allowed for this worktree right now."""
    checker = shutil.which(CHECKER)
    if harness() is None:
        return Verdict(allowed=False, why=f"no free harness: {WORKER} and pi are not installed")
    if checker is None:
        return Verdict(allowed=False, why=f"{CHECKER} is not installed")
    if not _public(checker, worktree):
        return Verdict(allowed=False, why="the repo is not public")
    if not (key := _key()):
        return Verdict(allowed=False, why="no gateway key")
    if (error := _gateway_error(key)) is not None:
        return Verdict(
            allowed=False, why="the free-model gateway is down", detail=error[0], unreachable=error[1]
        )
    return Verdict(allowed=True)
