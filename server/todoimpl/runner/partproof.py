"""A ticked part no passed live row names goes back to the live check, never to kuhy (T2467).

T2460 made Ship refuse such a part. The refusal rested in Needs you with work only a session can do (card
a5f05d17-0: the session had cut a heavy build to 19-29 s slices, the live check deferred that part's row
"after ship", and kuhy was told to "check it live or untick it", which he has no way to do). Now the part
goes back to the live check, `MAX_ROUNDS` times per Start: one turn that checks only the named parts and
writes only their rows, which the board merges into the stored report. After that the board unticks the
part itself and ships the proven ones; the part stays open for the next cycle. Only a run with no proven
part left rests, with Retry as its one step.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.repotask import files

from .files import NeedsYouError
from .parsing import parse_live

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState
    from todoimpl.repotask.model import Part

    from .pipeline import Driver

MAX_ROUNDS = 2  # proof rounds of the live check per Start
ROUNDS = "proof_rounds"  # state.extra: the rounds used
BRIEF = "proof_brief"  # state.extra: the running round's brief, until its report is settled
MAX_IMPLEMENT_NUDGES = 2  # extra implement turns per Start when Ship is entered with no part ticked
IMPLEMENT_NUDGES = "implement_nudges"  # state.extra: the extra turns used (scheduler.RESET clears it)
RETRY_BRIEF = (
    "none_ticked_brief"  # state.extra: the brief a Retry of the resting run hands the implement turn
)
NONE_TICKED = "No part is ticked: {open} are still open. Retry runs another implement turn."
NUDGE = "(runner) No part is ticked; finish and tick, or say with `A:` what stops you. Open: {open}"


def _said(part: Part, rows: list[dict[str, object]]) -> str:
    """One line for a part: what each of its rows said, or that none names it."""
    own = [
        f"{row['criterion']} {'deferred' if row['deferred'] else 'not done'} ({row['note']})"
        for row in rows
        if row["part"] == part.key
    ]
    return f"[{part.key}] {part.title}: " + ("; ".join(own) if own else "no criterion names it")


def _open(d: Driver) -> str:
    return "; ".join(f"[{p.key}] {p.title}" for p in files.unticked(d.ctx.run_dir, d.item))


def _none_ticked(d: Driver) -> str:
    """Send a run that reached Ship with no ticked part back to an implement turn; rest after the bound.

    Every route into Ship passes here (a normal `D:`, a killed turn's retry, a reship): the turn said neither
    `D:` with a tick nor `A:`, so it is unfinished (T2678: a session ended on a ScheduleWakeup that never
    resumed it). The brief names no tick command: the resumed session has it.
    """
    st = d.state
    used = int(st.extra.get(IMPLEMENT_NUDGES, 0))
    brief = NUDGE.format(open=_open(d))
    if used < MAX_IMPLEMENT_NUDGES and st.last_tag not in ("Q", "A"):
        st.extra.update({IMPLEMENT_NUDGES: used + 1, "nudge": brief})
        d.activity(
            f"no part is ticked, another implement turn ({used + 1}/{MAX_IMPLEMENT_NUDGES}): {_open(d)}"
        )
        return "implement"
    st.extra[RETRY_BRIEF] = brief
    names = ", ".join(f"[{p.key}] {p.title}" for p in files.unticked(d.ctx.run_dir, d.item))
    raise NeedsYouError(NONE_TICKED.format(open=names), "run_failed", stage="implement")


def resumed(d: Driver) -> None:
    """Hand an implement turn after the NONE_TICKED rest its brief: Retry restarted it with a fresh budget."""
    brief = d.state.extra.pop(RETRY_BRIEF, None)
    if brief and d.item.parts and not files.ticked(d.ctx.run_dir, d.item):
        d.state.extra.setdefault("nudge", brief)


def owed(d: Driver, report: str) -> str | None:
    """Return `live_check` while a ticked part lacks its proof and a round is left; None when Ship may go.

    Past the rounds the unproven parts are unticked here.
    With nothing ticked it returns `implement` (twice per Start), then raises NeedsYouError.
    """
    if not d.item.parts:  # a plain card: nothing to tick
        return None
    st, run_dir = d.state, d.ctx.run_dir
    ticked = files.ticked(run_dir, d.item)
    if not ticked:
        return _none_ticked(d)
    rows = parse_live(report)
    unproven = files.unproven(run_dir, d.item, rows)
    if not unproven:
        return None
    said = "; ".join(_said(part, rows) for part in unproven)
    used = int(st.extra.get(ROUNDS, 0))
    if used < MAX_ROUNDS:
        st.extra.update({ROUNDS: used + 1, BRIEF: said})
        d.activity(f"ship waits, the live check proves {len(unproven)} part(s) ({used + 1}/{MAX_ROUNDS})")
        return "live_check"
    if len(unproven) == len(ticked):
        msg = f"The live check proved no ticked part in {MAX_ROUNDS} more rounds ({said}): "
        raise NeedsYouError(msg + "Retry runs the live check again", "run_failed")
    files.untick(run_dir, [part.key for part in unproven])
    d.activity(f"left open, no live proof in {MAX_ROUNDS} more rounds: {said}")
    return None


def ask(st: RunState, redo: str) -> tuple[str, str]:
    """Return a live-check turn's brief and prompt: the checklist redo, a proof round, or the plain stage."""
    if redo:
        return redo, "live_checklist"
    brief = str(st.extra.get(BRIEF, ""))
    return brief, "live_proof" if brief else ""


def settled(st: RunState, report_file: Path, report: str) -> str:
    """Return the report to judge: a proof round wrote only its parts' rows, the stored one keeps the rest."""
    if BRIEF not in st.extra:
        return report
    del st.extra[BRIEF]
    whole = merged(str((st.live_check or {}).get("report_md", "")), report)
    report_file.write_text(whole, encoding="utf-8")
    return whole


def _criterion(line: str) -> str | None:
    rows = parse_live(line)
    return str(rows[0]["criterion"]).upper() if rows else None


def merged(old: str, new: str) -> str:
    """Return the stored report with each row the proof round wrote again replaced; new rows go last."""
    fresh = {cid: line for line in new.splitlines() if (cid := _criterion(line))}
    kept = [fresh.pop(cid, line) if (cid := _criterion(line)) else line for line in old.splitlines()]
    return "\n".join([*kept, *fresh.values()])
