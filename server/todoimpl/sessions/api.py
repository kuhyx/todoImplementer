"""``GET /api/sessions``: every interactive (manually started) session, open ones first.

Also the lookup the session mutations use, so that "is this id real, and
where does it live?" is answered from the same scan the user is looking at,
never from the request. Sessions a phone or page turn started or sent to
(`phonestore.py`) are listed whatever their entrypoint: running while their
turn runs, open ("waiting for you") once it ended until kuhy looks.
"""

from __future__ import annotations

import dataclasses
import os
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

from todoimpl.board.state import run_root
from todoimpl.sessions import devices, live, movable, phonestore, sendguard, where
from todoimpl.sessions.chain import Chains
from todoimpl.sessions.markstore import read_marks
from todoimpl.sessions.parse import USER_CHARS, Session
from todoimpl.sessions.scan import Scanner
from todoimpl.sessions.state import WINDOW_DAYS, StateCache
from todoimpl.term import asking, doneword
from todoimpl.tokens_api import paths

if TYPE_CHECKING:
    from todoimpl.sessions.commands import CommandRunner

__all__ = [
    "SCANNER",
    "STATE",
    "Scanner",
    "canonical_id",
    "find",
    "listing",
    "live_state",
    "marks_path",
    "open_sessions",
    "project_of",
    "projects_dir",
    "scan_all",
    "state_listing",
    "warm",
]

# One process-wide cache: GETs and mutations share it, so a resume right after
# a page load re-reads nothing.
SCANNER = Scanner(store=lambda: paths.user_path(".cache/todoImplementer/sessions-scan.json"))
# What each open session left running outside it (jobs, units, CI, errors): `sessions/state.py`.
STATE = StateCache()
# Open sessions in the order they need attention; everything done after them.
# `group` is that rank, sent with every row so the page sorts on it and never computes status itself.
_GROUP = {"needs_action": 0, "question": 1, "untagged": 2, "running": 3}
_DONE_GROUP = len(_GROUP)
# `abandoned`: its claude is gone and its last turn never finished (sessions/live.py)
_DONE_STATUSES = frozenset({"done", "continuing", live.ABANDONED})
TESTS = "test-sessions"  # the folder of the run root where a card's agent starts a session only to test the board


def throwaway(session: Session) -> bool:
    """Say whether a session is only a test: no list, board or notification may show it, yet `find` knows it.

    21b9c44a-0, 2026-12-29: one asked kuhy to allow its `rm` ("I get confused them with real cards").
    """
    root, cwd = run_root() / TESTS, Path(session.cwd)
    return cwd == root or root in cwd.parents


def _closed(session: Session, mark: dict[str, Any] | None) -> bool:
    """Say whether a session is done: its tag, his Done mark, or his "yes we are done" as its last prompt."""
    manual = mark.get("mark") if mark else None
    return session.status in _DONE_STATUSES or manual == "done" or doneword.said(session.last_user)


def projects_dir() -> Path:
    """Where Claude Code keeps one directory of transcripts per project."""
    return paths.user_path(".claude/projects")


def marks_path() -> Path:
    """Return the manual-mark store path, next to Claude Code's own state."""
    return paths.user_path(".claude/session-status.json")


def canonical_id(value: object) -> str | None:
    """Return ``value`` if it is a UUID in canonical form, else None.

    ``uuid.UUID`` alone also accepts braces, ``urn:uuid:``, upper case and
    no hyphens; only the spelling Claude Code writes is an id here, because
    the id ends up inside a shell command line.
    """
    if not isinstance(value, str):
        return None
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        return None
    return value if str(parsed) == value else None


def warm() -> None:
    """Fill the scan cache before the first request needs it (the server calls this once, at start)."""
    SCANNER.scan(projects_dir(), more=devices.projects())


def find(session_id: str) -> Session | None:
    """Look an id up in a (warm, cheap) rescan of the transcripts."""
    return _scan()[0].get(session_id)


def live_state(session_id: str) -> str | None:
    """Return busy or idle while an interactive claude, on any device, holds the session, else None."""
    return devices.running().get(session_id)


def scan_all() -> dict[str, Session]:
    """Return every listed session by id: the interactive ones and those a phone or page turn touched."""
    return _scan()[0]


@dataclasses.dataclass(frozen=True)
class _View:
    """One scan with what the rows need besides the sessions: live claudes and the phone store."""

    sessions: dict[str, Session]
    scanned: int
    live: dict[str, str]
    rows: dict[str, dict[str, Any]]


def _view(*, lazy: bool = False) -> _View:
    """Scan, settle each status by whether its claude still runs, then lay the phone and page turns over it."""
    rows = phonestore.settle()
    running = devices.running()
    sessions, scanned = SCANNER.scan(
        projects_dir(), frozenset(rows), lazy=lazy, more=devices.projects(), hot=running
    )
    settled = live.settle(sessions, running)
    return _View(_with_turns(settled, rows, running), scanned, running, rows)


def _scan() -> tuple[dict[str, Session], int]:
    """Scan the transcripts and settle each status (the lookup the mutations use)."""
    view = _view()
    return view.sessions, view.scanned


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).isoformat().replace("+00:00", "Z")


def _placeholder(session_id: str, row: dict[str, Any]) -> Session | None:
    """Return the row of a new session Claude has not written a transcript for yet, while it matters."""
    if not isinstance(row.get("cwd"), str) or not (
        row["state"] == phonestore.RUNNING or phonestore.waiting(row)
    ):
        return None
    prompt = str(row.get("prompt") or "")
    first = prompt.strip().splitlines()[0] if prompt.strip() else session_id
    return Session(
        id=session_id,
        cwd=row["cwd"],
        title=first[:100],
        status="untagged",
        last_ts=_iso(float(row["started"])),
        last_user=prompt[:USER_CHARS],
        last_assistant="",
        mtime_ns=int(float(row["started"]) * 1e9),
        path="",
        model=row.get("model") if isinstance(row.get("model"), str) else None,
    )


# A stopped turn's claude can still flush a line after the turn host saw it end.
_AFTER_END_SECONDS = 5


def _with_turns(
    sessions: dict[str, Session], rows: dict[str, dict[str, Any]], live_ids: dict[str, str]
) -> dict[str, Session]:
    """A running phone or page turn shows `running`; one that ended unseen is open (`untagged`).

    A turn that ended is not `running` because its transcript is fresh: `live.settle` reads a fresh one that
    stops on a tool call as busy, which is what a stopped turn leaves behind. Its claude is known gone, so
    unless one writes to it again (or a terminal holds it), it settles as a dead session would.
    """
    out = dict(sessions)
    for sid, row in rows.items():
        session = out.get(sid) or _placeholder(sid, row)
        if session is None:
            continue
        if row["state"] == phonestore.RUNNING:
            session = dataclasses.replace(session, status="running")
            out[sid] = session
            continue
        if session.status == "running" and sid not in live_ids and _quiet_since(session, row):
            session = dataclasses.replace(session, status=live.status(session, None, gone_on=False))
        if phonestore.waiting(row) and session.status in {"done", live.ABANDONED}:
            session = dataclasses.replace(session, status="untagged")
        out[sid] = session
    return out


def _quiet_since(session: Session, row: dict[str, Any]) -> bool:
    """Say whether nothing wrote to the transcript after the row's turn ended."""
    ended = row.get("ended")
    if not isinstance(ended, (int, float)):
        return False
    return session.mtime_ns / 1e9 <= ended + _AFTER_END_SECONDS


def _quote(text: str) -> str:
    """Single-quote for a POSIX shell, always, as the contract shows."""
    return "'" + text.replace("'", "'\\''") + "'"


def _project(cwd: str) -> str:
    """Return the short project name: the cwd's basename, or ``~`` for home."""
    home = os.environ.get("HOME", "").rstrip("/")
    if cwd.rstrip("/") == home:
        return "~"
    return PurePosixPath(cwd.rstrip("/")).name


project_of = _project  # the board's session cards (board/sessioncards.py)


def _row(
    runner: CommandRunner,
    session: Session,
    mark: dict[str, Any] | None,
    chains: Chains,
    ctx: sendguard.Context,
) -> dict[str, Any]:
    """Render one session in the frontend's JSON contract."""
    manual = mark.get("mark") if mark else None
    row = ctx.rows.get(session.id)
    waiting = phonestore.waiting(row)
    done = _closed(session, mark) and not waiting
    _, move_reason = movable.verdict(runner, session, manual)
    continued_by = chains.continued_by(session.id)
    pane = ctx.pane(session.id) if ctx.live.get(session.id) == "waiting" else None
    pane = pane if pane is not None and pane.startswith(where.OWN) else None  # a task card has its own buttons
    send_reason = sendguard.reason(session, ctx, continued_by["title"] if continued_by else None)
    return {
        "id": session.id,
        "cwd": session.cwd,
        "project": _project(session.cwd),
        "title": chains.title(session.id) or session.title,
        "status": session.status,
        "done": done,
        "group": _DONE_GROUP if done else _GROUP.get(session.status, 0),
        "mark": "manual" if manual == "done" else ("tag" if done else "open"),
        "manual_mark": manual,
        "last_ts": session.last_ts,
        "last_user": session.last_user,
        "last_assistant": session.last_assistant,
        "resume_command": f"cd {_quote(session.cwd)} && claude --resume {session.id}",
        "movable": move_reason is None,
        "move_reason": move_reason,
        "name": session.title,
        "continues": chains.continues(session.id),
        "continued_by": continued_by,
        "model": session.model,
        "send_ok": send_reason is None,
        "send_reason": send_reason,
        "device": devices.of(session.path),
        "stop_ok": row is not None and row["state"] == phonestore.RUNNING,
        "turn": phonestore.turn(row),
        "waiting": waiting,
        "asking": asking.shown(pane) if pane is not None else None,
    }


def _ordered(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group by urgency, newest first within each group."""
    rows = sorted(rows, key=lambda r: r["last_ts"] or "", reverse=True)
    return sorted(rows, key=lambda r: r["group"])


def listing(runner: CommandRunner) -> dict[str, Any]:
    """Return the whole session list with the scan's cost (the GET body); `runner` asks git for repos."""
    started = time.perf_counter()
    view = _view(lazy=True)
    marks = read_marks(marks_path())
    chains = Chains(view.sessions)
    ctx = sendguard.context(view.live, view.rows)
    listed = [s for s in view.sessions.values() if not throwaway(s)]
    rows = _ordered([_row(runner, s, marks.get(s.id), chains, ctx) for s in listed])
    elapsed = (time.perf_counter() - started) * 1000
    return {"sessions": rows, "scanned": view.scanned, "scan_ms": round(elapsed, 1)}


def state_listing(runner: CommandRunner) -> dict[str, Any]:
    """Return the outside-the-session state of each open session written in the last WINDOW_DAYS days.

    The GET body.
    """
    sessions, _ = _scan()
    marks = read_marks(marks_path())
    horizon_ns = time.time_ns() - WINDOW_DAYS * 86_400 * 1_000_000_000
    open_ones = [s for s in sessions.values() if not _closed(s, marks.get(s.id)) and s.mtime_ns >= horizon_ns]
    # Its jobs and units run on its own device: asking this PC about them would answer for another one.
    open_ones = [s for s in open_ones if devices.of(s.path) is None]
    return STATE.compute(runner, open_ones)


DONE_DAYS = 7  # a done session shows in the board's Done column this long after its last write
DONE_MAX = 100  # and at most this many of them, newest first


def board_sessions() -> tuple[list[Session], list[Session], Chains]:
    """Return the sessions the board shows: the open ones, the recently done ones, and their chains.

    Done holds the ones written in the last DONE_DAYS days, newest first, at most DONE_MAX, but no session a
    newer one continues (`cont-auto-` chains): the chain shows once, as its newest session (kuhy, 2026-12-15:
    "I cannot find yesterday's done cs2 session"; a done session used to leave the board altogether).
    """
    view = _view(lazy=True)  # each few seconds, for the relay and the page
    marks = read_marks(marks_path())
    chains = Chains(view.sessions)
    shown: list[Session] = []
    done: list[Session] = []
    horizon_ns = time.time_ns() - DONE_DAYS * 86_400 * 1_000_000_000
    for s in view.sessions.values():
        if throwaway(s):
            continue
        if not _closed(s, marks.get(s.id)) or phonestore.waiting(view.rows.get(s.id)):
            shown.append(s)
        elif s.mtime_ns >= horizon_ns and chains.continued_by(s.id) is None:
            done.append(s)
    done.sort(key=lambda s: -s.mtime_ns)
    return shown, done[:DONE_MAX], chains


def open_sessions() -> tuple[list[Session], Chains]:
    """Return the sessions the board shows as cards (the ones the list shows open) and their chains."""
    shown, _, chains = board_sessions()
    return shown, chains
