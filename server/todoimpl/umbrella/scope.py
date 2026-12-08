"""An umbrella child's live check judges its own repo's part of the note, not the whole note (T2687).

Live (60efce36-0, 2026-12-08): the utils child's note asked for a library change and then "roll the new lib
version into the apps", 13 other repos. Its `task.md` said "never edit another repo" (T2464), but its `plan.md`
criterion read "see the task satisfied": the live check judged the rollout too, saw it not done, and the child
went to Needs you with its own part done. The criterion now names this repo's part; work in other repos goes
in the report as a follow-up and holds nothing open. `rescope` rewrites a plan written before.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from todoimpl import atomic

if TYPE_CHECKING:
    from pathlib import Path

OLD: Final = "C1. I run the changed thing for real and see the task satisfied."
CRITERION: Final = (
    "C1. I run the changed thing for real and see this repo's part of the task satisfied. Work the note asks "
    "of other repos (rolling a change out into other apps) is theirs, not this repo's: I name it in the "
    "report as a follow-up and it does not hold C1 open."
)


def rescope(cdir: Path) -> bool:
    """Put `CRITERION` in place of the old whole-note one in the child's `plan.md`; True when it changed."""
    plan = cdir / "plan.md"
    try:
        text = plan.read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        return False
    lines = text.splitlines(keepends=True)
    if not any(line.rstrip("\n") == OLD for line in lines):
        return False
    atomic.write_text(plan, "".join(CRITERION + "\n" if line.rstrip("\n") == OLD else line for line in lines))
    return True
