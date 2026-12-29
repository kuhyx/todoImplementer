"""Keep each terminal card's status in its run state (`extra["term"]`), every `EVERY` seconds (DOCS-term.md).

`board/status.compute` maps it to the card's one status. A change is published on the card's bus, so the page
and the phone refresh. The watcher stops only a session that handed off long ago (`leftovers.close`). It starts one
only when something killed it (`revive.comeback`), and types only what kuhy sent during a handoff or such a comeback
(`deliver.flush`).
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Any

from todoimpl.board import state as store

from . import deliver, held, host, leftovers, madefiles, revive, status
from .driver import STAGE

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

log = logging.getLogger("todoimpl.term")
EVERY = 3.0
KEY = "term"
MADE = "made"  # the newest file its session made: a later turn that names none keeps it


def cards(root: Path) -> list[str]:
    """Return the cards whose run rests at stage `term`."""
    out = []
    for path in root.glob("*/state.json"):
        try:
            st = store.peek(path.parent)
        except Exception:  # noqa: BLE001, S112 - one bad state never stops the watch
            continue
        if st is not None and st.stage == STAGE:
            out.append(st.task_id)
    return out


def refresh(root: Path, card: str, now: float, publish: Callable[[str, dict[str, Any]], None],
            lock: threading.Condition | None = None) -> bool:  # fmt: skip
    """Read one card's session (tmux and files, outside `lock`) and store its view; True when it changed."""
    run_dir = root / card
    view = status.read(run_dir, alive=host.alive(card), now=now, screen=lambda: host.screen(card)).as_dict()
    seen = store.peek(run_dir)
    if view["kind"] == "ended":
        view |= revive.killed(run_dir, card, now, seen.extra if seen is not None else {})
    made = madefiles.newest(view.get("transcript"), run_dir / "wt") or (seen.extra.get(MADE) if seen else None)
    if seen is not None and seen.stage == STAGE and seen.extra.get(KEY) == view and seen.extra.get(MADE) == made:
        return False
    with lock or threading.Lock():
        st = store.load(run_dir)
        if st is None or st.stage != STAGE or (st.extra.get(KEY) == view and st.extra.get(MADE) == made):
            return False
        st.extra[KEY] = view
        if made:
            st.extra[MADE] = made
        st.updated = now
        store.save(run_dir, st)
    publish(card, {"type": "stage", "stage": STAGE, "term": view["kind"]})
    return True


def hand_over(root: Path, card: str, now: float) -> bool:
    """Send the messages kuhy wrote during the card's handoff to its new session; True when they went."""
    if not (root / card / held.FILE).is_file():
        return False
    st = store.load(root / card)
    return st is not None and st.stage == STAGE and deliver.flush(st, root / card, card, now)


def start(root: Path, clock: Callable[[], float], publish: Callable[[str, dict[str, Any]], None],
          closed: Callable[[], bool], lock: threading.Condition) -> threading.Thread:  # fmt: skip
    """Start the watch thread; it ends once `closed()` says the engine is closing."""

    def loop() -> None:
        swept = 0.0
        while not closed():
            if sweep := clock() - swept >= leftovers.EVERY:
                swept = clock()
            for card in cards(root):
                try:
                    refresh(root, card, clock(), publish, lock)
                    revive.comeback(root, card, clock(), publish, lock)
                    hand_over(root, card, clock())
                    if sweep:
                        leftovers.close(root / card, card, clock())
                except Exception:
                    log.exception("term watch of %s failed", card)
            with lock:
                lock.wait_for(closed, timeout=EVERY)

    thread = threading.Thread(target=loop, name="term-watch", daemon=True)
    thread.start()
    return thread
