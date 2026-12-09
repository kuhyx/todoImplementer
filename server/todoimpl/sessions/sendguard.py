"""Whether a phone or page prompt may go into a session now, and if not, why (the `send_reason` texts).

One guard for the list's `send_ok` / `send_reason` and for `POST /api/sessions/send` itself, so a button and
the route never disagree. In order:

- a phone or page turn already runs in it: "a turn is already running" (checked first: it is the likeliest);
- an interactive claude holds the session (`live.running`): "open in a terminal on the PC";
- its cwd is gone: "its folder <path> no longer exists";
- it went on in a `cont-auto-<id>` session: "it went on in <that session's title>";
- a phone or page turn already runs in it: "a turn is already running";
- `MAX_RUNNING` phone or page turns run (outside the board's slots): "3 phone turns already running";
- the allowance gate a high-priority card meets (`usage/hold.held`, the plan limit `credits/route.choose`
  waits on): its own reason.

The night refusal is not here: it is the relay worker's (`relay/worker.by_day`), so it holds for the phone only.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from todoimpl.board.state import run_root
from todoimpl.credits import route
from todoimpl.tokens_api import paths
from todoimpl.usage import hold
from todoimpl.usage.limits import limit_state

from . import phonestore

if TYPE_CHECKING:
    from pathlib import Path

    from .parse import Session

MAX_RUNNING: Final = 3
TERMINAL: Final = "open in a terminal on the PC"
RUNNING: Final = "a turn is already running"
CAPPED: Final = f"{MAX_RUNNING} phone turns already running"


@dataclass(frozen=True)
class Context:
    """What the guard reads once per request: live claudes, the store's rows, the gate's reason."""

    live: dict[str, str]
    rows: dict[str, dict[str, Any]]
    gate: str | None

    @property
    def running(self) -> int:
        """Return how many phone or page turns run now."""
        return phonestore.running_count(self.rows)


def _when(epoch: float | None) -> str:
    return time.strftime("%a %H:%M", time.localtime(epoch)) if epoch else "it lifts"


def gate(root: Path | None = None, now: float | None = None) -> str | None:
    """Return why the allowance gate holds a high-priority turn now, None when it lets one start."""
    root = run_root() if root is None else root
    now = time.time() if now is None else now
    if hold.held(root, now, hold.HIGH):
        until = _when(hold.until(root, now))
        if hold.level(root, now) == hold.ALL:
            return f"the weekly reserve holds every turn until {until}"
        share = hold.allowance(root, now)
        allowed = f" ({share:.0%} of the week)" if share is not None else ""
        return f"over today's allowance{allowed} until {until}"
    choice = route.choose(root, now)
    limit = limit_state(root)
    if choice.route is None or limit.active(now):  # a phone turn runs on the plan, never on the credits
        return f"the plan limit holds turns until {_when(choice.until or limit.until)}"
    return None


def context(live: dict[str, str], rows: dict[str, dict[str, Any]] | None = None) -> Context:
    """Read the store (settling ended turns) and the gate once."""
    return Context(live, phonestore.settle() if rows is None else rows, gate())


def folder_reason(cwd: str) -> str | None:
    """Return the missing-folder reason, None when the cwd is there."""
    if cwd and paths.sysroot_path(cwd).is_dir():
        return None
    return f"its folder {cwd or '(none)'} no longer exists"


def reason(session: Session, ctx: Context, gone_on: str | None) -> str | None:
    """Return why a send into `session` is refused now, None when it may go (`gone_on`: continuation title)."""
    own = ctx.rows.get(session.id)
    if own is not None and own.get("state") == phonestore.RUNNING:
        return RUNNING  # its own phone or page turn, before anything it could be mistaken for
    if session.id in ctx.live:
        return TERMINAL
    if (missing := folder_reason(session.cwd)) is not None:
        return missing
    if gone_on is not None:
        return f"it went on in {gone_on}"
    return start_reason(ctx, ctx.rows.get(session.id))


def start_reason(ctx: Context, row: dict[str, Any] | None = None) -> str | None:
    """Return why no new phone or page turn may start (this session's own turn, the cap, the gate)."""
    if row is not None and row.get("state") == phonestore.RUNNING:
        return RUNNING
    if ctx.running >= MAX_RUNNING:
        return CAPPED
    return ctx.gate
