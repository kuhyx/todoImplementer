"""A board on a scratch run root never works in kuhy's real checkouts (kuhy, 2026-12-12).

A live check started a second server with only `TODOIMPL_HOME` moved: its runs resolved `kuhyx/tutor` to
the real `~/src/tutor` and left a worktree holding the live card's `todo/<id>` branch there, which stopped
that card. A server whose run root is not the live one must also get a scratch `TODOIMPL_SRC` (or a scratch
HOME); `tests/e2e/sandbox.py` sets both.
"""

from __future__ import annotations

import os
import pwd
from pathlib import Path

from todoimpl.board.state import run_root


def real_home() -> Path:
    """Return the account's home from the password database: a scratch $HOME does not move it."""
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def refusal() -> str | None:
    """Return why this server must not start, or None: the live board, or a sandbox with its own src root."""
    home = real_home()
    if run_root().resolve() == (home / ".cache" / "todoImplementer").resolve():
        return None
    src = Path(os.environ.get("TODOIMPL_SRC") or Path.home() / "src").resolve()
    real_src = (home / "src").resolve()
    if src != real_src and real_src not in src.parents:
        return None
    return (
        f"run root {run_root()} is not the live board's, but repos resolve to {src} (kuhy's checkouts): "
        "set TODOIMPL_SRC to a scratch dir, or start the sandbox with tests/e2e/sandbox.py"
    )
