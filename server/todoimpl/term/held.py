"""Messages kuhy sends while a card's session hands off, kept in `<run dir>/term-held.json` for the next one.

The capped session refuses every prompt, and the one that continues it starts only when the old one's
background agents have handed off (`capped.pending`), up to 15 min later. A file, not memory: a deploy
restarts the board.
`term/watch.py` gives them to the new session (`deliver.flush`).
"""

from __future__ import annotations

import json
import threading
from typing import TYPE_CHECKING

from todoimpl.atomic import write_text

from . import capped, host, inputbox, status

if TYPE_CHECKING:
    from pathlib import Path

FILE = "term-held.json"
LOCK = threading.Lock()  # Send runs on an HTTP thread, the flush on the watch's
# Seconds a new session's input box may stay unready (or hold a draft) before the paste goes anyway.
BOX_WAIT = 60.0


def texts(run_dir: Path) -> list[str]:
    """Return the messages held for the card's next session, oldest first."""
    try:
        data = json.loads((run_dir / FILE).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return []
    return [text for text in data if isinstance(text, str)] if isinstance(data, list) else []


def add(run_dir: Path, text: str) -> None:
    """Hold one more message."""
    write_text(run_dir / FILE, json.dumps([*texts(run_dir), text], ensure_ascii=False))


def clear(run_dir: Path) -> None:
    """Forget the held messages: they were sent."""
    (run_dir / FILE).unlink(missing_ok=True)


def due(run_dir: Path, card: str, now: float) -> bool:
    """Say whether the held messages can go: the new session shows an empty input box, or none ever came."""
    term = status.read_term(run_dir)
    if capped.pending(term.get("session_id"), now=now):
        return False
    back = term.get("revived")  # revive.REVIVED: brought back after a kill, its SessionStart may still come
    since = max([float(term.get("started_at") or 0), *(back if isinstance(back, list) else [])])
    fresh = now - since < BOX_WAIT
    return not (fresh and host.alive(card)) or inputbox.ready(card)
