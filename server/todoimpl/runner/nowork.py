"""Free implement turns that hand in no work go back to implement, on Claude (kuhy, 2026-12-07).

Card 3f9de200-0: the implement turn on the free models only read files, ticked its part and ended on `D:`.
The live check found no code and asked kuhy with `A:`, so the card stopped in Needs you. Now:

- `guard` runs before a live check. When the implement turn ran free, no part was ticked `--no-code`, and
  the worktree has no change against its base, the live check is skipped. Its ticks are taken back and the
  card goes back to implement in a fresh session.
- `bounce` runs when a live check sends the card back to implement (open rows) after a free implement turn.
- Both set `KEY`, which takes the run off the free route for good (`chain._free`, `chain.free_child`), so the
  next turn runs on the plan or the credits, or waits for them.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Final

from todoimpl.repotask import change, files

if TYPE_CHECKING:
    from todoimpl.board.state import RunState

    from .pipeline import Driver

KEY: Final = "free_no_work"
WHY: Final = "the free models handed in no working code: Claude runs this card's turns now"
TAIL: Final = (
    "(runner) The last implement turn ran on the free models and left no change in the worktree: no commit, "
    "no edit, no new file. Its part ticks were taken back. Do the work the plan names now, commit it in the "
    "worktree, then tick each part."
)


def off_free(st: RunState | None) -> bool:
    """Say whether the free models failed this run: its turns never go free again."""
    return st is not None and bool(st.extra.get(KEY))


def _ran_free(st: RunState) -> bool:
    entry = st.sessions.get("implement")
    return isinstance(entry, dict) and entry.get("route") == "free"


def _drop_free(st: RunState) -> None:
    """Forget every session the free models ran: a pi session cannot resume on Claude."""
    for role, entry in list(st.sessions.items()):
        if isinstance(entry, dict) and entry.get("route") == "free":
            st.sessions.pop(role)


def guard(d: Driver) -> str | None:
    """Return `implement` when a free implement turn left the worktree as it was; None runs the live check."""
    st, run_dir = d.state, d.ctx.run_dir
    if off_free(st) or not _ran_free(st) or not st.worktree or not st.base_sha:
        return None
    ticks = files.read(run_dir)
    if ticks.no_code or change.changed(Path(st.worktree), st.base_sha) is not False:
        return None
    files.untick(run_dir, list(ticks.done))
    st.extra[KEY] = True
    st.extra["failure_tail"] = TAIL
    _drop_free(st)
    d.activity(WHY)
    return "implement"


def bounce(d: Driver) -> None:
    """Take the run off the free route when its live check sends free work back to implement."""
    st = d.state
    if not off_free(st) and _ran_free(st):
        st.extra[KEY] = True
        _drop_free(st)
        d.activity(WHY)
