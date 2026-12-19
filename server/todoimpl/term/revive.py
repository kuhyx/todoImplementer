"""After a reboot, each terminal card's session comes back in its tmux pane (DOCS-term-reboot.md).

kuhy, 2026-12-19: his own sessions come back after a reboot (cc-token-lens `cc_revive.py`); the board's must too.
A reboot ends the board's tmux server and every `ti-<card>` in it. Before, such a card read `ended` and waited
for a Send. Now the server's start resumes it (`claude --resume <id>`, as `term/driver.resume`) when:
- the card rests at stage `term` and has a session (`term.json` `session_id`);
- its tmux session is gone. A claude that quit leaves a dead pane (`remain-on-exit`), and Done ends the stage,
  so a missing session means the tmux server went away: a reboot, a power cut, the unit restarted;
- he did not quit that claude himself (`end_reason` `prompt_input_exit`).
A turn the reboot cut (a prompt with no Stop after it) gets `NOTE` as its next prompt; an idle one just resumes.
A deploy or board restart keeps tmux, so it revives nothing.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from todoimpl.board import state as store

from . import host, status
from .driver import STAGE, resume

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

log = logging.getLogger("todoimpl.term")
NOTE = "(board) The PC restarted while you were working (reboot or power cut). Carry on from where you stopped."
QUIT = "prompt_input_exit"  # SessionEnd reason when he quit claude himself (/exit, Ctrl-D)


def cut(term: dict[str, Any]) -> bool:
    """Say whether the session was mid-turn: its last prompt has no Stop after it."""
    prompt, stop = term.get("prompt_at"), term.get("stop_at")
    return isinstance(prompt, (int, float)) and not (isinstance(stop, (int, float)) and stop >= prompt)


def wanted(root: Path, card: str) -> tuple[str, str | None] | None:
    """Return (session id, next prompt) when the card's session should come back, None when not."""
    st = store.load(root / card)
    if st is None or st.stage != STAGE:
        return None
    term = status.read_term(root / card)
    sid = term.get("session_id")
    if not isinstance(sid, str) or not sid or term.get("end_reason") == QUIT or host.exists(card):
        return None
    return sid, NOTE if cut(term) else None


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
            resume(st, root / card, found[0], found[1])
        except Exception:
            log.exception("reviving the terminal session of %s failed", card)
            continue
        back.append(card)
        text = "The PC restarted: its terminal session resumed" + (" mid-turn" if found[1] else "")
        publish(card, {"type": "activity", "at": now, "kind": "system", "text": text, "tool": None})
    return back
