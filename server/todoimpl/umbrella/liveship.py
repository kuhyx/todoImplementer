"""A child whose live check still saw criteria open after its ladder: work on, then ship (T2687).

Split out of `revive.py`. `live_again` sends it back to implement from its report, `MAX_LIVE_REVIVES` times;
then `live_ship` ships an automatic ticket's committed work, and the errors loop files it again if it recurs.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.errors.marks import own
from todoimpl.repotask import change
from todoimpl.runner import live, retry
from todoimpl.runner.parsing import parse_criteria, parse_live

from . import scope
from .revivephone import COUNTERS
from .revivephone import back_to as _back_to

if TYPE_CHECKING:
    from todoimpl.board.state import RunState


LIVE_REVIVES = "live_revives"  # times a child went back to implement after its live-check ladder (T2687)
MAX_LIVE_REVIVES = 2
LIVE_WHY = "its live check still saw work left after its fix rounds: it works on from the report"


def live_again(st: RunState, run_dir: Path, now: float) -> bool:
    """Send a child back to implement when its live check still saw criteria open after the ladder (T2687).

    Live (60efce36-0, 2026-12-08): the dufs-cloud child's third live check read "PARTLY FIXED": the login and
    the queue row now survived a reinstall, but the queued file lost its read grant, and the report said what
    to do next. One fix round and one fresh-session retry were spent, so the child sat in Needs you though the
    work was plainly the session's. It works on from that report, its counts afresh, `MAX_LIVE_REVIVES` times
    per child (a Retry does not reset this bound); the plan's criterion is rescoped to its repo first.
    """
    failed = st.stage == "failed" and st.extra.get("failed_stage") == "live_check"
    if not failed or not (st.error or "").startswith(live.STILL_OPEN):
        return False
    used = int(st.extra.get(LIVE_REVIVES, 0))
    report = str((st.live_check or {}).get("report_md", "")).strip()
    if used >= MAX_LIVE_REVIVES or not report:
        return False
    scope.rescope(run_dir)
    st.extra[LIVE_REVIVES] = used + 1
    for key in COUNTERS:
        st.extra.pop(key, None)
    st.extra["failure_tail"] = report
    _back_to(st, "implement")
    retry.pause(st, now, LIVE_WHY)
    return True


LIVE_SHIPPED = "live_shipped"  # an automatic child shipped its work with its live check still open (T2687)


def live_ship(st: RunState, run_dir: Path) -> bool:
    """Ship an automatic child's work once its live revives are spent; True when it went to Checks (T2687).

    Live (3443110d-0, 2026-12-13): two kartka perf tickets (details.chapters 5.3 s -> 1.8 s, reader.page cold
    chapters) spent both revives on Sonnet with real commits and each sat in Needs you, though the ticket says
    "Never hand it to kuhy" and kuhy's rule is running or done. Its committed work goes through Checks (green
    tests still gate it) and Ship; the open criteria are recorded as `partial`. No follow-up note: when the
    error comes back after the deploy, the errors loop files it again ("Regression: seen again"), so the
    next round starts from the shipped code. A child with no change against its base, or kuhy's own, stays.
    """
    failed = st.stage == "failed" and st.extra.get("failed_stage") == "live_check"
    if not failed or not (st.error or "").startswith(live.STILL_OPEN) or st.extra.get(LIVE_SHIPPED):
        return False
    if int(st.extra.get(LIVE_REVIVES, 0)) < MAX_LIVE_REVIVES or not own(str(st.extra.get("note_body", ""))):
        return False
    if not st.worktree or not st.base_sha or change.changed(Path(st.worktree), st.base_sha) is not True:
        return False
    plan = run_dir / "plan.md"
    criteria = parse_criteria(plan.read_text(encoding="utf-8")) if plan.is_file() else []
    report = str((st.live_check or {}).get("report_md", ""))
    found = live.verdict(parse_live(report), criteria)
    st.extra[LIVE_SHIPPED] = 1
    st.extra["partial"] = {"done": found.done, "open": found.open_ids, "deferred": found.deferred}
    for key in COUNTERS:
        st.extra.pop(key, None)
    _back_to(st, "checks")
    return True
