"""A check whose hook asks for the repo's stamp runner gets it run by the board, then runs once more (T2687).

tutor's pre-commit `pytest` hook passes only on a pass stamp for the staged tree. The stamp comes from
`.venv/bin/python scripts/pytest_stamp.py run`, called again and again (each call < 60 s, exit 75 while
chunks are left) until it writes the stamp. A rebase makes a new tree, so `pre-commit run --all-files` after
Ship's rebase failed at once with "no pass stamp; each call < 60 s, repeat until done: <command>". The
rerun and the fix turns met the same wall, and card 60efce36-0 stopped at "Checks went red after the
rebase on origin/main: pre-commit" (60efce36-16). The board now does what the hook asks: it runs that command
(the repo's own, named by the repo's own hook) while it exits 75, at most `CALLS` times. When the command
ends with 0, the check runs once more. Another exit is the check's result, and the log shows why it failed.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

ASK = re.compile(r"repeat until done:\s*(\S[^\n]*?)\s*$", re.MULTILINE)
MORE = 75  # the runner's "progress saved, call again" (EX_TEMPFAIL)
CALLS = 60  # one call runs ~45 s of chunks: a full suite of 20 chunks takes ~10 calls
CALL_TIMEOUT = 120.0  # seconds one call may run; the runner itself stops starting chunks at 45 s


def asked(output: str) -> str | None:
    """Return the command a failed check's output asks to repeat until done, None when it asks for none."""
    found = ASK.findall(output)
    return found[-1] if found else None


def run(command: str, call: Callable[[str, float], int | None]) -> int | None:
    """Call `command` while it exits `MORE`; return its last exit (None: a call timed out)."""
    code: int | None = MORE
    for _ in range(CALLS):
        code = call(command, CALL_TIMEOUT)
        if code != MORE:
            return code
    return code
