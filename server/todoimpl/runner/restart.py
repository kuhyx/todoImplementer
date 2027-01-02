"""Where a (re)start of a run begins: spec or plan for a fresh one, the stage a failed one stopped in."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from todoimpl.umbrella.sched import start_stage

from . import deployline, hold

if TYPE_CHECKING:
    from todoimpl.board.state import RunState
    from todoimpl.todo_mcp.items import Item

INTERRUPTED = "Ship was interrupted by a restart"  # the error older servers parked a cut Ship with
SPEC_MARKER = re.compile(r"^\s*(done|verify|done_check)\s*:", re.IGNORECASE | re.MULTILINE)
RESUMABLE = ("spec", "plan", "implement", "live_check", "checks")


def needs_spec(item: Item) -> bool:
    """Spec runs only when the note says neither a done_check nor done/verify lines."""
    return item.done_check is None and not SPEC_MARKER.search(item.body)


def restart_stage(st: RunState, item: Item) -> str:
    """Return the stage a (re)start enters: the failed stage, the gate after a failed ship."""
    failed = st.extra.get("failed_stage") if st.stage == "failed" else None
    cut = str(st.error).startswith(INTERRUPTED)  # a restart cut the Ship (also the legacy "gate" form)
    deploying = str(st.error).startswith((deployline.PREFIX, deployline.INSTALL_PREFIX))  # T2686: the APK too
    if (failed == "shipping" and deploying) or (
        failed in ("shipping", "gate") and cut
    ):  # Ship is idempotent (pushed.json, origin): it goes on, no second click
        return "shipping"
    fresh = start_stage(item.body, st, "plan" if st.extra.get("spec_ok") or not needs_spec(item) else "spec")
    if failed in ("shipping", "gate"):  # a failed Ship goes again: back to the gate only where one is held
        return "gate" if hold.held() else "shipping"
    return str(failed) if failed in RESUMABLE else fresh
