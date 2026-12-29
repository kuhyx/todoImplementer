"""Send, Open, Allow or Deny, and Done on one of kuhy's own sessions shown on the board (DOCS-term.md, "His own sessions").

The board never types into a terminal it does not own. A session whose claude runs in kuhy's own terminal
is taken over on Send once it does nothing (`takeover.py`, kuhy 2026-12-19): that claude ends and resumes with
the text in `ti-s-<id8>`; while it works Send says so. A session the board hosts (a pane of
`tmux -L todoimpl`) takes Send as a paste, as Claude Code queues typed text mid-turn. A session whose claude
has quit resumes on Send in a new board tmux session `ti-s-<id8>`: `claude --resume <id> <text>` through
his own wrapper in the session's cwd, so it is a board-hosted session from then on, with his hooks, his
model and the 150k handoff, like his terminal.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.board.state import run_root
from todoimpl.term import asking, host, keys, madefiles, opener, shellpane

from . import api, devices, live, mark, markstore, phonestore, phoneturn, remote, sendguard, takeover, where
from .chain import Chains
from .result import MutationResult

if TYPE_CHECKING:
    from todoimpl.newtask import noteimages

    from .parse import Session

LOCK = threading.Lock()
SESSION_PREFIX = where.OWN  # host key `s-<id8>`: tmux session `ti-s-<id8>`, never a card id (`<note8>-<n>`)


@dataclass(frozen=True, slots=True)
class Live:
    """A live claude of one session: its state (busy, waiting at a prompt, idle) and where it runs."""

    state: str
    place: where.Place
    pid: int | None = None


def key(session_id: str) -> str:
    """Return the host key a resumed session gets: `s-<id8>`."""
    return f"{SESSION_PREFIX}{session_id[:8]}"


def own(card: str | None) -> bool:
    """Say whether a board tmux key is one of kuhy's sessions (not a card's `ti-<card>`)."""
    return card is not None and card.startswith(SESSION_PREFIX)


def board_card(session: Session, place: where.Place | None) -> bool:
    """Say whether a session is a board card's own (its run folder, or a card's tmux pane): never his."""
    if place is not None and place.card is not None and not own(place.card):
        return True
    root, cwd = run_root(), Path(session.cwd)
    return cwd == root or root in cwd.parents


def lives() -> dict[str, Live]:
    """Return {session id: Live} of every live interactive claude."""
    panes = where.panes()
    return {sid: Live(state, where.of(pid, panes), pid) for sid, (pid, state) in live.processes().items()}


def send_reason(session: Session, found: Live | None, gone_on: str | None) -> str | None:
    """Return why Send cannot go into the session now, None when it can (a paste, or a resume in tmux)."""
    if devices.of(session.path) is not None:
        return sendguard.away_reason(session, gone_on)
    if found is not None and own(found.place.card):
        return None
    if found is not None and (why := takeover.blocker(found.pid, found.place.terminal)) is not None:
        return why
    if (missing := sendguard.folder_reason(session.cwd)) is not None:
        return missing
    if gone_on is not None:
        return f"it went on in {gone_on}"
    return None


def open_reason(found: Live | None, path: str = "") -> str | None:
    """Return why Open cannot show the session now, None when it can (a board-hosted live session)."""
    if (away := devices.reason(path)) is not None:
        return away
    if found is None:
        return "its claude is not running: Send resumes it"
    if not own(found.place.card):
        return f"it runs in {found.place.terminal} on the PC"
    if opener.display() is None:
        return opener.NO_DISPLAY
    return None


def _refused(reason: str, session_id: str) -> MutationResult:
    return MutationResult(ok=False, refused=True, summary=reason, stderr=reason, session=session_id)


def _unmark(session_id: str) -> None:
    """Drop a hand mark: a session kuhy sends to again is open again."""
    path = api.marks_path()
    marks = markstore.read_marks(path)
    if marks.pop(session_id, None) is not None:
        mark.write_marks(path, marks)


def send(session_id: str, text: str, images: tuple[noteimages.Ref, ...] = ()) -> MutationResult:
    """Type `text` into the session as kuhy would: a paste into its board pane, or a resume in a new one.

    A session of another device takes it there (`remote.py`). Raises noteimages.ImageError on a bad image.
    """
    sessions = api.scan_all()
    session = sessions.get(session_id)
    if session is None:
        return _refused(f"No session {session_id}.", session_id)
    if devices.of(session.path) is not None:
        result = remote.send(session, text, images)
        if result.ok:
            _unmark(session_id)
        return result
    if images:
        text, _ = phoneturn.prompt_of(text, images, phoneturn.run_dir_of(session_id))
    with LOCK:
        found = lives().get(session_id)
        continued = Chains(sessions).continued_by(session_id)
        reason = send_reason(session, found, continued["title"] if continued else None)
        if reason is not None:
            return _refused(reason, session_id)
        try:
            if found is not None and found.place.card is not None:
                if shellpane.held(found.place.card):
                    if not own(found.place.card):
                        return _refused("A shell holds its terminal: send from the task's card", session_id)
                    shellpane.clear(found.place.card)
                    line = host.claude_line(None, resume=session_id, text=text)
                    host.start(found.place.card, Path(session.cwd), None, line)
                    return MutationResult(ok=True, refused=False, summary="Resumed.", session=session_id)
                keys.send(found.place.card, text)
                asking.dismiss(found.place.card)  # else it waits behind a prompt, as in term/deliver.py
                return MutationResult(ok=True, refused=False, summary="Sent.", session=session_id)
            if found is not None and found.pid is not None:  # in his own terminal, doing nothing
                done = takeover.move(session_id, session.cwd, found.pid, found.place.terminal, text)
                _unmark(session_id)
                return MutationResult(ok=True, refused=False, summary=done, session=session_id)
            card = key(session_id)
            if host.alive(card):
                return _refused(f"{host.name(card)} runs another claude", session_id)
            line = host.claude_line(None, resume=session_id, text=text)
            host.start(card, Path(session.cwd), None, line)
        except (RuntimeError, OSError) as exc:
            return _refused(str(exc), session_id)
        _unmark(session_id)
        return MutationResult(
            ok=True, refused=False, summary=f"Resumed in {host.name(card)}.", session=session_id
        )


def answer(session_id: str, ask: str, *, allow: bool) -> MutationResult:
    """Press Yes or No at the prompt `ask` the session's claude waits at, in its board pane (DOCS-term-asking.md).

    A pane that shows another prompt by now, or none, is refused: a late tap never lets a new command run.
    """
    with LOCK:  # a Send presses No at the same prompt
        found = lives().get(session_id)
        if found is None:
            return _refused("Its claude is not running.", session_id)
        if found.place.card is None or not own(found.place.card):  # a task card's prompt has its own buttons
            return _refused(f"It runs in {found.place.terminal} on the PC: answer it there", session_id)
        try:
            asking.answer(found.place.card, ask, allow=allow)
        except (RuntimeError, OSError) as exc:
            return _refused(str(exc), session_id)
    return MutationResult(ok=True, refused=False, summary="Allowed." if allow else "Denied.", session=session_id)


def open_window(session_id: str) -> MutationResult:
    """Open the board-hosted session in a Terminator window on kuhy's display."""
    found = lives().get(session_id)
    if (reason := open_reason(found)) is not None:
        return _refused(reason, session_id)
    assert found is not None  # noqa: S101 - open_reason checked it
    assert found.place.card is not None  # noqa: S101 - open_reason checked it
    try:
        opener.open_window(found.place.card)
    except (RuntimeError, OSError) as exc:
        return _refused(str(exc), session_id)
    return MutationResult(ok=True, refused=False, summary="Opened.", session=session_id)


def open_made(session_id: str, *, folder: bool) -> MutationResult:
    """Open the newest file the session made, or its folder, on kuhy's display (term/madefiles.py)."""
    session = api.find(session_id)
    path = madefiles.newest(session.path) if session is not None and devices.of(session.path) is None else None
    try:
        madefiles.show(path or "", folder=folder)
    except (RuntimeError, OSError) as exc:
        return _refused(str(exc), session_id)
    return MutationResult(ok=True, refused=False, summary="Opened.", session=session_id)


def done(session_id: str) -> MutationResult:
    """Mark the session done; a board-hosted one also ends, as closing its terminal would.

    One in kuhy's own terminal is only marked: the board never ends a claude it does not host.
    """
    if api.find(session_id) is None:
        return _refused(f"No session {session_id}.", session_id)
    found = lives().get(session_id)
    if "busy" in (devices.elsewhere().get(session_id), found.state if found is not None else None):  # kuhy, 2026-12-16: Done only once it thinks about nothing
        return _refused("Claude is still working: Done waits until it stops.", session_id)
    if found is not None and own(found.place.card) and found.place.card is not None:
        host.kill(found.place.card)
    path = api.marks_path()
    marks = markstore.read_marks(path)
    marks[session_id] = {"mark": "done", "at": int(time.time())}
    try:
        mark.write_marks(path, marks)
    except OSError as exc:
        return MutationResult.failure(f"Could not write {path}.", stderr=str(exc))
    phonestore.mark_seen((session_id,))
    return MutationResult(ok=True, refused=False, summary="Done.", session=session_id)
