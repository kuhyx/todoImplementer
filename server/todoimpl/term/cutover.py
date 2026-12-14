"""Move a card the old stage pipeline ran into its terminal session (DOCS-term.md, "Cutover"; plan Step 3).

A card the pipeline ran has a Claude session of its own (`state.session_id`, its transcript in the
worktree's project folder). Its next drive resumes that session in `ti-<card>` instead of starting a new one:
- with his notes sent since, when there are any;
- idle, with no prompt, when its last reply waits on him (a `Q:` or `A:` tag): it shows what it asked;
- else with "continue", as he would type.
A headless turn of the pipeline that still runs ends first, an umbrella child's too: resuming a live
session would fork it, and two sessions in one worktree undo each other's edits.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from todoimpl.runner import adopt, orphans

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from todoimpl.board.state import RunState

CONTINUE = "continue"
POLL = 5.0  # seconds between two looks at the old turn
WAITS_ON_HIM = ("Q", "A")


def moves(st: RunState, stage: str) -> bool:
    """Say whether this drive moves a pipeline card into its own session (not a terminal card's restart)."""
    return bool(st.session_id) and stage not in {st.stage, st.extra.get("failed_stage")}


def text_of(st: RunState, notes: list[str]) -> str | None:
    """Return the prompt the resumed session gets: his notes, nothing (it waits on him) or "continue"."""
    if notes:
        return "\n\n".join(notes)
    return None if st.last_tag in WAITS_ON_HIM else CONTINUE


def _dirs(run_dir: Path) -> list[Path]:
    """Return the card's run dir and its umbrella children's: each child's turn edits a worktree too."""
    return [run_dir, *sorted(p for p in (run_dir / "children").glob("*") if p.is_dir())]


def _runs(turn_dir: Path) -> bool:
    rec = orphans.read(turn_dir)
    if rec is None:
        return False
    pid, start = (rec.host_pid, rec.host_start) if rec.host_pid is not None else (rec.pid, rec.start)
    return orphans.alive(pid, start)


def old_turn_runs(run_dir: Path) -> bool:
    """Say whether a headless turn of the pipeline still runs for this card or one of its children."""
    return any(_runs(d) for d in _dirs(run_dir))


def wait_old_turn(
    run_dir: Path, cancelled: Callable[[], bool], sleep: Callable[[float], None] = time.sleep
) -> bool:
    """Wait until the old headless turn ends, then forget its record; False: he cancelled (it is stopped)."""
    while old_turn_runs(run_dir):
        if cancelled():
            for turn_dir in _dirs(run_dir):
                adopt.abandon(turn_dir)
            return False
        sleep(POLL)
    for turn_dir in _dirs(run_dir):
        orphans.clear(turn_dir)
    return True
