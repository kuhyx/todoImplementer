"""Is a repo archived on GitHub? It refuses every push, so its umbrella child is dropped (T1924).

Any failure (no gh, no network, an unknown repo) reads as "not archived": the child then runs as before and a
refused push still reaches kuhy the usual way.
"""

from __future__ import annotations

import subprocess

from todoimpl.board import retired

GH = "gh"
TIMEOUT = 15.0


def answer(repo: str) -> bool | None:
    """Return GitHub's `.archived` for `repo`, None when gh gives no answer (no network at boot, T2664)."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed tool, the repo name as one argument, no shell
            [GH, "api", f"repos/{repo}", "--jq", ".archived"],
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return None
    said = done.stdout.strip()
    return said == "true" if done.returncode == 0 and said in {"true", "false"} else None


def archived(repo: str) -> bool:
    """Return True when `gh api repos/<repo>` says `.archived` is true, or kuhy retired it (`retired`)."""
    return retired.reason(repo) is not None or answer(repo) is True
