"""Whether a phone or page prompt may go into a session now, and if not, why (the `send_reason` texts).

One guard for the list's `send_ok` / `send_reason` and for `POST /api/sessions/send` itself, so a button and
the route never disagree. In order:

- a phone or page turn already runs in it: "a turn is already running" (checked first: it is the likeliest);
- an interactive claude holds the session (`live.running`): in a pane of the board's tmux (a card's `ti-<card>`,
  or `ti-s-<id8>`) the send may go, as the text is typed into that pane (kuhy, 2026-12-14: "i would like those
  sessions to be runnable and interactable through the app"), and none of the checks below applies, as nothing new
  starts; in his own terminal the board takes it over into its tmux (`takeover.py`, kuhy 2026-12-19: "i dont care
  that session started or is running in terminator"), once it does nothing: while it works, "Claude is working in
  Terminator on the PC: Send takes it over once it stops"; its folder must still be there;
- it is on another device: the send goes there over ssh (`remote.py`), and the device's own answer is relayed;
  one with no ssh host is "it is on your phone: go on there";
- its cwd is gone: "its folder <path> no longer exists";
- it went on in a `cont-auto-<id>` session: "it went on in <that session's title>";
- a phone or page turn already runs in it: "a turn is already running";
- `MAX_RUNNING` phone or page turns run (outside the board's slots): "3 phone turns already running";
- the plan limit (`credits/route.choose`): its own reason. No board hold (daily allowance, weekly reserve)
  stops kuhy's own sessions, as none stops his terminal (kuhy 2026-12-14).

The night refusal is not here: it is the relay worker's (`relay/worker.by_day`), so it holds for the phone only.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final

from todoimpl.board.state import run_root
from todoimpl.credits import route
from todoimpl.tokens_api import paths
from todoimpl.usage.limits import limit_state

from . import devices, live, phonestore, takeover, where

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from .parse import Session

MAX_RUNNING: Final = 3
RUNNING: Final = "a turn is already running"
CAPPED: Final = f"{MAX_RUNNING} phone turns already running"


@dataclass(frozen=True)
class Context:
    """What the guard reads once per request: live claudes, the store's rows, the gate, where each claude runs.

    A live claude with no known place reads as one in a terminal of kuhy's.
    """

    live: dict[str, str]
    rows: dict[str, dict[str, Any]]
    gate: str | None
    places: dict[str, where.Place] = field(default_factory=dict)
    pids: dict[str, int] = field(default_factory=dict)

    def pane(self, session_id: str) -> str | None:
        """Return the board tmux key of the pane the session's live claude runs in, None when it runs in none."""
        place = self.places.get(session_id)
        return place.card if session_id in self.live and place is not None else None

    @property
    def running(self) -> int:
        """Return how many phone or page turns run now."""
        return phonestore.running_count(self.rows)


def _when(epoch: float | None) -> str:
    return time.strftime("%a %H:%M", time.localtime(epoch)) if epoch else "it lifts"


def gate(root: Path | None = None, now: float | None = None) -> str | None:
    """Return why the plan limit holds a turn now, None when it lets one start.

    These are kuhy's own sessions: like his terminal, no board hold (daily allowance, weekly reserve) stops
    them, only the plan limit itself (kuhy 2026-12-14).
    """
    root = run_root() if root is None else root
    now = time.time() if now is None else now
    choice = route.choose(root, now)
    limit = limit_state(root)
    if choice.route is None or limit.active(now):  # a phone turn runs on the plan, never on the credits
        return f"the plan limit holds turns until {_when(choice.until or limit.until)}"
    return None


def pids(ids: Iterable[str]) -> dict[str, int]:
    """Return the pid of each of these live claudes."""
    wanted = set(ids)
    return {sid: pid for sid, (pid, _) in live.processes().items() if sid in wanted} if wanted else {}


def places(ids: Iterable[str] | dict[str, int]) -> dict[str, where.Place]:
    """Return where each of these live claudes runs (ids, or {id: pid}): a board tmux pane, or his terminal."""
    found = ids if isinstance(ids, dict) else pids(ids)
    if not found:
        return {}
    panes = where.panes()
    return {sid: where.of(pid, panes) for sid, pid in found.items()}


def context(running: dict[str, str], rows: dict[str, dict[str, Any]] | None = None) -> Context:
    """Read the store (settling ended turns), the gate and where each live claude runs, once."""
    found = pids(running)
    return Context(running, phonestore.settle() if rows is None else rows, gate(), places(found), found)


def held(place: where.Place | None, pid: int | None = None) -> str | None:
    """Return why a live claude cannot take a send now, None when it can.

    In a board pane the text is typed into it; in his own terminal the board takes it over once it does nothing
    (`takeover.blocker`). With no pid known it can only be named.
    """
    if place is not None and place.card is not None:
        return None
    return takeover.blocker(pid, place.terminal if place is not None else where.OTHER)


def folder_reason(cwd: str) -> str | None:
    """Return the missing-folder reason, None when the cwd is there."""
    if cwd and paths.sysroot_path(cwd).is_dir():
        return None
    return f"its folder {cwd or '(none)'} no longer exists"


def away_reason(session: Session, gone_on: str | None) -> str | None:
    """Return why no send can go to a session of another device; what only the device knows, it says itself."""
    if (away := devices.send_reason(session.path)) is not None:
        return away
    return f"it went on in {gone_on}" if gone_on is not None else None


def reason(session: Session, ctx: Context, gone_on: str | None) -> str | None:
    """Return why a send into `session` is refused now, None when it may go (`gone_on`: continuation title)."""
    own = ctx.rows.get(session.id)
    if own is not None and own.get("state") == phonestore.RUNNING:
        return RUNNING  # its own phone or page turn, before anything it could be mistaken for
    if devices.of(session.path) is not None:
        return away_reason(session, gone_on if session.id not in ctx.live else None)
    if session.id in ctx.live:
        if (why := held(ctx.places.get(session.id), ctx.pids.get(session.id))) is not None:
            return why
        return None if ctx.pane(session.id) is not None else folder_reason(session.cwd)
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
