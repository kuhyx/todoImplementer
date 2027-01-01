"""kuhy's own Claude Code sessions as board cards (DOCS-term.md, "His own sessions"; plan Step 2: one view).

Each session the sessions list shows open (`sessions/api.board_sessions`) becomes a small card in the same
columns, by the terminal-card rules (`term/status.py`): its claude busy, or its handoff on the way
(`term/capped.py`), is Working (Running); one at a prompt of Claude Code's own is Needs you with what it asks
(b6f1e5cb, 2026-12-29: it read "says done" in the middle of its work); a turn that
ended and hands him work (`term/needs.py`) or carries an `A:`/`Q:` tag is Needs you; one that ended with
nothing for him says it is done (kind `finished`), and that too is Needs you: kuhy reads its last turns,
then clicks Done or types "yes we are done" (term/doneword.py; kuhy, 2026-12-15: "I think 'Finished' column
is stupid"). A done session of the last days is kind `done`, in Done. A board card's own session (its run
folder, its `ti-<card>` pane) never shows here. The answer never breaks the board: a failure is an empty list.
"""

from __future__ import annotations

import logging
import shlex
from datetime import datetime
from typing import TYPE_CHECKING, Any

from todoimpl.sessions import api, devices, termsession
from todoimpl.sessions.started import started
from todoimpl.term import asking, capped, host, madefiles, needs, step

if TYPE_CHECKING:
    from todoimpl.sessions.chain import Chains
    from todoimpl.sessions.parse import Session
    from todoimpl.sessions.termsession import Live

log = logging.getLogger(__name__)
CURRENT = 200  # characters of the card's line
ASKS = 1000  # characters of what a resting session hands him: a heading and the steps under it
ASKING = frozenset({"needs_action", "question"})  # the old status tags that wait for him
MAY_RUN = "May it run this? It picks No after 2 minutes:"
WAITS = "Claude waits at a question in its terminal."


def _epoch(session: Session) -> float:
    """Return when the session last wrote: its last record's time, else the transcript's mtime."""
    if session.last_ts:
        try:
            return datetime.fromisoformat(session.last_ts).timestamp()
        except ValueError:
            pass
    return session.mtime_ns / 1e9


def _last_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1][:CURRENT] if lines else ""


def _asks(found: Live) -> str:
    """Return what a claude at a prompt of its own asks; only a pane of the board's can be read."""
    card = found.place.card
    ask = asking.read(host.screen(card)) if card is not None else None
    if ask is None:
        return WAITS
    return "\n".join(part for part in (MAY_RUN, ask.command, ask.reason) if part)[:ASKS]


def kind(session: Session, found: Live | None) -> tuple[str, str]:
    """Return (kind, card line): working, needs or finished, as a terminal card reads."""
    if found is not None and found.state == "waiting":
        return "needs", _asks(found)
    busy = found.state == "busy" if found is not None else session.status == "running"
    if busy or capped.pending(session.id):
        return "working", _last_line(session.last_user)
    asks = needs.lines(session.last_assistant)
    if asks or session.status in ASKING:
        return "needs", ("\n".join(asks) if asks else _last_line(session.last_assistant))[:ASKS]
    return "finished", _last_line(session.last_assistant)


def card(session: Session, found: Live | None, chains: Chains, *, done: bool = False) -> dict[str, Any]:
    """Return the session_card object of one session; `done` is one he closed (Done, or the magic words)."""
    what, line = ("done", _last_line(session.last_assistant)) if done else kind(session, found)
    place = found.place if found is not None else None
    hosted = place is not None and place.card is not None and termsession.own(place.card)
    continued = chains.continued_by(session.id)
    at = step.of(session.path) if what == "working" else None
    return {
        "id": session.id,
        "title": chains.title(session.id) or session.title or session.id,
        "project": api.project_of(session.cwd),
        "cwd": session.cwd,
        "kind": what,
        "column": {"working": "running", "done": "done"}.get(what, "needs_you"),
        "current": line,
        "updated": _epoch(session),
        "started": started((chains.root(session.id) or session).path),  # a handoff keeps its place
        "model": session.model,
        "terminal": found.place.terminal if found is not None else None,
        "attach_command": host.attach_command(found.place.card)
        if hosted and found and found.place.card
        else None,
        "resume_command": f"cd {shlex.quote(session.cwd)} && claude --resume {session.id}",
        "send_reason": termsession.send_reason(session, found, continued["title"] if continued else None),
        "open_reason": termsession.open_reason(found, session.path),
        "device": (away := devices.of(session.path)),
        "file": madefiles.newest(session.path) if away is None else None,
    } | ({"step": at} if at is not None else {})


def cards() -> list[dict[str, Any]]:
    """Return the session cards, newest first; [] when anything fails (the board must still answer)."""
    try:
        sessions, done, chains = api.board_sessions()
        if not sessions and not done:
            return []
        found = termsession.lives()

        def own(group: list[Session]) -> list[Session]:
            return [s for s in group if not termsession.board_card(s, found[s.id].place if s.id in found else None)]

        built = [card(s, found.get(s.id), chains) for s in own(sessions)]
        built += [card(s, found.get(s.id), chains, done=True) for s in own(done)]
    except Exception:
        log.exception("session cards failed")
        return []
    return sorted(built, key=lambda c: -c["updated"])
