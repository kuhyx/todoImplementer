"""A terminal card's session that kuhy did not end comes back by itself (DOCS-term-reboot.md).

After a reboot (`revive`, at the server's start). kuhy, 2026-12-19: his own sessions come back after a reboot
(cc-token-lens `cc_revive.py`); the board's must too. A reboot ends the board's tmux server and every `ti-<card>`
in it. The server's start resumes such a card (`claude --resume <id>`, as `term/driver.resume`) when:
- the card rests at stage `term` and has a session (`term.json` `session_id`);
- its tmux session is gone. A claude that ended leaves a dead pane (`remain-on-exit`), and Done ends the stage,
  so a missing session means the tmux server went away: a reboot, a power cut, the unit restarted;
- he did not quit that claude himself (`quit_by_him`).
A deploy or board restart keeps tmux, so it revives nothing.

After a kill (`killed` and `comeback`, from the watch). The pane is dead and he did not quit it. 2026-12-24
11:38: the slice's memory cap killed an emulator and a build, systemd ended the whole tmux scope around each, and
four cards at work read "the session ended: Send resumes it" (kuhy, 21b9c44a-0: "says session ended but it did
not"). Such a session resumes `WAITS` seconds after its death; after that many comebacks in an hour it stays ended.

A session at work when it died (`midway`) gets a note as its next prompt; an idle one just resumes. So does one
whose turn the overseer stopped over the day's cap (`autopilot.HALT`): it goes on when the cap lifts.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import TYPE_CHECKING, Any

from todoimpl.atomic import write_text
from todoimpl.board import autorun
from todoimpl.board import state as store

from . import capped, held, host, lastturn, status
from .driver import STAGE, resume

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from todoimpl.board.state import RunState

log = logging.getLogger("todoimpl.term")
NOTE = (
    "(board) The PC restarted while you were working (reboot or power cut). What you ran in the background is gone: "
    "check it, then carry on from where you stopped."
)
KILLED = (
    "(board) Something killed your session while you were working, most likely the memory limit all cards share. "
    "What it ran in the background may be gone too: check, then carry on from where you stopped."
)
QUIT = "prompt_input_exit"  # SessionEnd reason when he quit claude himself (/exit, Ctrl-D)
VIEW = "term"  # run.extra: what the watch last read (watch.KEY)
CUT = "cut"  # the view's kind while a killed session waits for its comeback: the card stays Working
REVIVED = "revived"  # term.json: when the board brought the session back after a kill
WAITS = (15.0, 60.0, 300.0)  # seconds from the death to the 1st, 2nd and 3rd comeback within WITHIN
WITHIN = 3600.0


def quit_by_him(term: dict[str, Any]) -> bool:
    """Say whether he quit the claude himself. `end_reason` alone may be an older session's: a start drops only `ended_at`."""
    return term.get("end_reason") == QUIT and term.get("ended_at") is not None


def cut(term: dict[str, Any]) -> bool:
    """Say whether the session was mid-turn: its last prompt has no Stop after it."""
    prompt, stop = term.get("prompt_at"), term.get("stop_at")
    return isinstance(prompt, (int, float)) and not (isinstance(stop, (int, float)) and stop >= prompt)


def _stopped(extra: dict[str, Any], term: dict[str, Any]) -> bool:
    """Say whether the overseer stopped the session's last turn: its transcript has no end, yet it rests."""
    return autorun.stopped(extra, lastturn.last_write(term.get("transcript")))


def midway(extra: dict[str, Any], term: dict[str, Any]) -> bool:
    """Say whether the session was at work when it died; `extra`: its run's, with the last view the watch stored.

    A Stop is no proof of rest: a Stop hook may have sent it on (5fdd2bf6-0, 2026-12-24), or its builds ran.
    """
    if _stopped(extra, term) or lastturn.declined(term.get("transcript")):
        return False
    view = extra.get(VIEW)
    seen = view if isinstance(view, dict) else {}
    if seen.get("kind") == CUT:
        return bool(seen.get("midway"))
    return seen.get("kind") == "working" or cut(term) or lastturn.open_turn(term.get("transcript"))


def _comebacks(term: dict[str, Any], now: float) -> list[float]:
    found = term.get(REVIVED)
    times = found if isinstance(found, list) else []
    return [at for at in times if isinstance(at, (int, float)) and now - at < WITHIN]


def _due(term: dict[str, Any], card: str, now: float) -> float | None:
    """Return when the card's killed session comes back, None when it does not."""
    sid, used = term.get("session_id"), len(_comebacks(term, now))
    if not isinstance(sid, str) or not sid or quit_by_him(term) or used >= len(WAITS):
        return None
    at = host.died(card)
    return None if at is None or capped.pending(sid, now=now) else at + WAITS[used]


def _keep_stopped(st: RunState, term: dict[str, Any], now: float) -> bool:
    """Carry the overseer's stop over to the session that comes back; True when `st` changed.

    The resume may write to the transcript, which would read as a turn kuhy started: the stop counts from now. A
    session the context cap handed off starts to work at once instead: the overseer looks at it afresh.
    """
    if not _stopped(st.extra, term):
        return False
    fresh = capped.handoff(str(term.get("session_id"))) is not None
    marks = {"halted": None, "asked": None, "cap": None} if fresh else {"halted": now}
    st.extra[autorun.KEY] = {**autorun.record(st.extra), **marks}
    return True


def killed(run_dir: Path, card: str, now: float, extra: dict[str, Any]) -> dict[str, Any]:
    """Return what an `ended` view changes to when something killed the session, {} when it just ended."""
    term = status.read_term(run_dir)
    if (due := _due(term, card, now)) is not None:
        at = time.strftime("%H:%M", time.localtime(due))
        line = f"something killed its session: it resumes by itself at {at}"
        return {"kind": CUT, "line": line, "midway": midway(extra, term)}
    if len(_comebacks(term, now)) >= len(WAITS) and not quit_by_him(term):
        return {"line": f"something killed its session {len(WAITS) + 1} times in an hour: Send resumes it"}
    return {}


def comeback(root: Path, card: str, now: float, publish: Callable[[str, dict[str, Any]], None],
             lock: threading.Condition | None = None) -> bool:  # fmt: skip
    """Resume the card's killed session once it is due; True when it started.

    `lock` (the scheduler's) keeps Cancel and Done out, `held.LOCK` a Send that resumes it at the same moment.
    """
    run_dir = root / card
    seen = store.peek(run_dir)
    if seen is None or (seen.extra.get(VIEW) or {}).get("kind") != CUT:
        return False
    with lock or threading.Lock(), held.LOCK:
        st, term = store.load(run_dir), status.read_term(run_dir)
        due = _due(term, card, now)
        if st is None or st.stage != STAGE or due is None or now < due:
            return False
        on = midway(st.extra, term)
        _keep_stopped(st, term, now)
        term[REVIVED] = [*_comebacks(term, now), now]  # before the start: one that fails counts too
        write_text(run_dir / status.FILE, json.dumps(term))
        resume(st, run_dir, str(term["session_id"]), KILLED if on else None)
        store.save(run_dir, st)
    text = "Something killed its terminal session (memory?): resumed" + (" mid-turn" if on else "")
    publish(card, {"type": "activity", "at": now, "kind": "system", "text": text, "tool": None})
    return True


def starting(run_dir: Path, card: str, now: float) -> bool:
    """Say whether the board just brought the session back and it takes no typing yet."""
    last = max(_comebacks(status.read_term(run_dir), now), default=0.0)
    return now - last < held.BOX_WAIT and not held.due(run_dir, card, now)


def wanted(root: Path, card: str) -> tuple[str, str | None] | None:
    """Return (session id, next prompt) when the card's session should come back, None when not."""
    st = store.load(root / card)
    if st is None or st.stage != STAGE:
        return None
    term = status.read_term(root / card)
    sid = term.get("session_id")
    if not isinstance(sid, str) or not sid or quit_by_him(term) or host.exists(card):
        return None
    return sid, NOTE if midway(st.extra, term) else None


def revive(root: Path, publish: Callable[[str, dict[str, Any]], None], now: float) -> list[str]:
    """Resume every terminal card a reboot cut off; return their ids. A card that fails is logged and left."""
    back = []
    for path in sorted(root.glob("*/term.json")):
        card = path.parent.name
        try:
            found = wanted(root, card)
            if found is None:
                continue
            st = store.load(root / card)
            assert st is not None  # noqa: S101 - wanted loaded it
            if _keep_stopped(st, status.read_term(root / card), now):
                store.save(root / card, st)
            resume(st, root / card, found[0], found[1])
        except Exception:
            log.exception("reviving the terminal session of %s failed", card)
            continue
        back.append(card)
        text = "The PC restarted: its terminal session resumed" + (" mid-turn" if found[1] else "")
        publish(card, {"type": "activity", "at": now, "kind": "system", "text": text, "tool": None})
    return back
