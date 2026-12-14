"""The gate of a repo that has a gate-stamp pre-push hook: the stamp tool's own steps.

A repo with `scripts/check_gate_stamp.sh` refuses a push whose tree its tool has not stamped, so the visit's
`gate`/`test` command (which never stamps) left the final push red ("no stamp", "stamped tree is X", "the
change needs the FULL suite", signature `nolimit-push`). In such a repo the gate is the tool's own steps:
`full --list` names the hook ids, `step <id>` runs one and records it; the last one writes the stamp for
`HEAD^{tree}`. Run after both commits, they gate and stamp the tree that is pushed, so the gate runs once
(the way `runner/gatehost.py` runs them). No ids means the tool wants the stamp written directly.
"""

from __future__ import annotations

import re
import shlex
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

TOOL = "scripts/check_gate_stamp.sh"
# stdout only: a warning on stderr must not become a hook id; a failed listing shows its stderr instead
LIST = (
    f'err=$(mktemp); bash {TOOL} full --list 2>"$err"; rc=$?; [ "$rc" -eq 0 ] || cat "$err" >&2; '
    'rm -f "$err"; exit "$rc"'
)
WRITE = f"bash {TOOL} write"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def present(tree: Path) -> bool:
    """Say whether the checkout has the stamp tool (and so a pre-push hook that wants its stamp)."""
    return (tree / TOOL).is_file()


def commands(lines: Iterable[str]) -> list[str]:
    """Return one `step <id>` command per listed hook id, or the direct `write` when there are none.

    A line that is not a hook id (the tool's own chatter) is skipped.
    """
    ids = [line.strip() for line in lines if ID.fullmatch(line.strip())]
    return [f"bash {TOOL} step {shlex.quote(i)}" for i in ids] or [WRITE]
