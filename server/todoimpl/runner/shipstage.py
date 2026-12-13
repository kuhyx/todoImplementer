"""The shipping stage: squash, rebase, gate, push, deploy and close one run (DOCS-landing.md)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.board.status import SHIP_STEP
from todoimpl.umbrella import bounce
from todoimpl.umbrella.note import is_umbrella
from todoimpl.umbrella.run import run as run_umbrella

from . import appfix, deploy, partproof, shipfix
from .checks import discover
from .deploy import DeployFailedError
from .deployheal import DirtyCheckoutError
from .deployline import NoDeployLineError
from .gate import GateRedError
from .parsing import parse_live
from .ship import CommitRefusedError, RedAfterRebaseError, ShipPlan, ship
from .shipfix import MAX_SHIP_FIXES
from .worktree import base_ref, repo_dir

if TYPE_CHECKING:
    from todoimpl.board.state import RunState

    from .pipeline import Driver


def _word(row: dict[str, object]) -> str:
    return "deferred" if row["deferred"] else "done" if row["done"] else "not done"


def live_summary(report: str) -> str:
    """One line per criterion of the live check, for the close evidence."""
    rows = parse_live(report)
    return "\n".join(f"live {r['criterion']}{_key(r)}: {_word(r)} ({r['note']})" for r in rows)


def _key(row: dict[str, object]) -> str:
    return f" [{row['part']}]" if row["part"] else ""


TIMED_OUT = re.compile(r"timed? ?out|timeout", re.IGNORECASE)
SLOW_RED = (
    "(runner) A check or test that timed out is red, and the fix is yours. A rerun is no fix, and neither is a "
    'verdict of "only load": the board already reran it, and machine load is how this PC always runs. A test '
    "that passes alone but overruns its slot in the check (a chunk cap, a hook's time limit) is too slow for "
    "where it runs. Make it fit: speed it up, give it its own chunk or slot, or move a test that needs a real "
    "toolchain out of the fast selection to the place the repo runs slow tests. Then run the check again "
    "until it passes."
)


def red_brief(st: RunState, output: str) -> str:
    """Return the fix turn's brief for checks red after the rebase: a child owns old red, a timeout is red.

    Live (60efce36-16, kuhyx/tutor, 2026-12-13): the stamp runner's chunk 3 holds a real Lean test (about 28
    s alone) and overran its 55 s cap under load. Both fix turns said "load only, changed no code", the rerun
    timed out again and the card stopped in Needs you.
    """
    tail = bounce.red_tail(st, output)
    return f"{SLOW_RED}\n\n{tail}" if TIMED_OUT.search(output) else tail


def _ship_plan(d: Driver, wt: Path, live: str) -> ShipPlan:
    """Build the ship's plan; its `step` hook puts the step the ship is in on the card's line (T2060)."""
    st = d.state

    def step(name: str) -> None:
        st.extra[SHIP_STEP] = name
        d.save()
        d.activity(f"shipping: {name}")

    checks = discover(wt, d.item.done_check)
    return ShipPlan(
        repo_dir(d.item.repo), wt, str(st.branch), d.item, checks, d.ctx.run_dir, d.ctx.check_timeout, live,
        str(st.base_sha or ""), step,
    )  # fmt: skip


def _heal(d: Driver, failed: GateRedError | NoDeployLineError | DeployFailedError) -> str:
    """Send a failure Claude can fix to the session's fix turn (`shipfix.heal` raises a rerun or kuhy's)."""
    d.activity(shipfix.heal(d.state, failed, d.ctx.now()))
    if isinstance(failed, NoDeployLineError):  # the new line must reach origin: squash it, never skip deploy
        deploy.forget(d.ctx.run_dir)
    return "implement"


def shipping(d: Driver) -> str | None:
    """Ship the run (an umbrella ships its children); return `shipped`, or the stage a refusal sends it to."""
    if is_umbrella(d.item.body):  # Ship ships every child at its gate
        return run_umbrella(d)  # type: ignore[arg-type]
    st, wt = d.state, Path(str(d.state.worktree))
    report = str((st.live_check or {}).get("report_md", ""))
    # A child ships only on green checks, whatever path led here (T1955); a ticked part with no live proof
    # goes back to the live check (T2467).
    if (back := "checks" if bounce.unverified(st) else partproof.owed(d, report)) is not None:
        return back
    live = live_summary(report)
    plan = _ship_plan(d, wt, live)
    st.extra.pop(SHIP_STEP, None)
    try:
        st.ship = ship(plan, d.ctx.client, d.ctx.now, allow_empty=st.auto_ship)
    except (CommitRefusedError, RedAfterRebaseError) as refused:  # the session fixes it first (T1226, T2008)
        fixes, cap = int(st.extra.get("ship_fixes", 0)), bounce.check_cap(st, MAX_SHIP_FIXES)
        if fixes >= cap:
            raise
        d.activity(f"ship refused, the session fixes it ({fixes + 1}/{cap}): {refused.text[:100]}")
        st.extra.update(ship_fixes=fixes + 1, failure_tail=red_brief(st, refused.output), reship=True)
        return "implement"
    except DirtyCheckoutError as blocked:  # kuhy's edits block the deploy's pull: wait, never touch them
        shipfix.wait_for_edits(st, blocked, d.ctx.now())
    except (GateRedError, NoDeployLineError, DeployFailedError) as failed:  # Claude's to fix (T2340-T2343)
        return _heal(d, failed)
    sha = st.ship["commit"]
    appfix.shipped(d.ctx.root, d.ctx.run_dir, d.item, sha, d.ctx.now())  # no commit: stray tickets (T2518)
    if sha:
        st.head_sha = sha
    if sha and "pushed_at" not in st.ship:  # ship() closed it because the session pushed it already (T1865)
        d.activity(f"closed: the session already pushed {sha[:12]}")
        return "shipped"
    d.activity(
        f"shipped {sha[:12]} to origin/{base_ref(plan.repo)[1]}" if sha else "closed with no code change"
    )
    return "shipped"
