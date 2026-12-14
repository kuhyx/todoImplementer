"""Settle a live check: rows against the plan's criteria, then pass, fix, accept partly, or ask kuhy."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from todoimpl.errors.marks import signatures

from .parsing import parse_criteria, parse_live

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState


CRITERION_ID = re.compile(r"C\d+")
AFTER_SHIP = re.compile(r"\bafter[ -]ship", re.IGNORECASE)  # a `[~]` row's reason: only the ship proves it
BOARD_URL = "http://127.0.0.1:8786"  # the loopback board (auth.DEFAULT_ORIGINS[0]); its #task= opens a card
STILL_OPEN = "The live check still saw criteria not done"
JUDGED = (STILL_OPEN, "follow-up note failed")  # errors the judge wrote; a rule change may undo them


@dataclass
class Verdict:
    """Live-check outcome per criterion id: done, open (id, why) and deferred to after the ship."""

    done: list[str] = field(default_factory=list)
    open: list[tuple[str, str]] = field(default_factory=list)
    deferred: list[str] = field(default_factory=list)
    seen: dict[str, str] = field(default_factory=dict)  # what the live check saw for each done criterion

    @property
    def open_ids(self) -> list[str]:
        """Ids of the criteria not done."""
        return [cid for cid, _ in self.open]


def verdict(rows: list[dict[str, object]], criteria: list[str]) -> Verdict:
    """Judge report rows; a plan criterion missing from the report counts as not done."""
    seen = {
        str(r["criterion"]).upper()
        if CRITERION_ID.fullmatch(str(r["criterion"]).upper())
        else str(r["criterion"]): r
        for r in rows
    }
    numbered = any(CRITERION_ID.fullmatch(key) for key in seen)
    expected = [f"C{i}" for i in range(1, len(criteria) + 1)] if numbered else []
    out = Verdict()
    for cid in [*expected, *(key for key in seen if key not in expected)]:
        row = seen.get(cid)
        if row is None:
            out.open.append((cid, "missing from the live check report"))
        elif row["deferred"]:
            out.deferred.append(cid)
        elif row["done"]:
            out.done.append(cid)
            out.seen[cid] = str(row["note"])
        else:
            out.open.append((cid, str(row["note"])))
    return out


def _criterion(cid: str, criteria: list[str]) -> str:
    index = int(cid[1:]) - 1 if CRITERION_ID.fullmatch(cid) else -1
    text = criteria[index] if 0 <= index < len(criteria) else ""
    return f"- {cid}: {text}" if text else f"- {cid}"


DONE_NOTE = 300  # chars of a met criterion's live check note in a follow-up (the earlier card has it all)
OPEN_NOTE = 800  # an open one's: what the next run starts from (T2647: notes stay under 15 KB)


def _note(text: str, size: int) -> str:
    return text if len(text) <= size else text[: size - 1].rstrip() + "…"


def followup_body(found: Verdict, criteria: list[str], card: str, title: str) -> str:
    """Link the earlier card, then what it got done and what is left here, each with the plan text."""
    lines = [f"Earlier task: {title} ({card}) {BOARD_URL}/#task={card}", ""] if card else []
    if found.done:
        lines.append("Done in the earlier task:")
        for cid in found.done:
            lines += [_criterion(cid, criteria), f"  live check: {_note(found.seen[cid], DONE_NOTE)}"]
        lines.append("")
    lines.append("To do here:")
    for cid, note in found.open:
        lines += [_criterion(cid, criteria), f"  live check: {_note(note, OPEN_NOTE)}"]
    if found.deferred:
        lines += ["", "Deferred until after the ship:"]
        lines += [_criterion(cid, criteria) for cid in found.deferred]
    return "\n".join(lines)


def keep_signatures(text: str) -> str:
    """Return the ticket's `Error-Signature:` lines for its follow-up (T2647), empty for a note of kuhy's.

    Without them a ticket's leftover was a plain note: the merge put three of them on a new umbrella that ran
    on Sonnet at medium priority and waited for a click (0435e3bb). With them it is still the ticket: the
    fold puts it back on the free or the private one-note, automatic and on Haiku or the free models.
    """
    lines = [f"Error-Signature: {key}" for key in signatures(text)]
    return "\n\n" + "\n".join(lines) if lines else ""


def ship_wait(report: str, criteria: list[str]) -> bool:
    """Say whether a checklist leaves nothing open and every `[~]` row waits only for the ship (T2684).

    Such a live check is finished: Ship comes next and its rows become the after-ship follow-up. An `A:` that
    asks kuhy for "the ship" then repeats the rows; it must not park the card in Needs you, since kuhy has
    nothing to do (ab42e0a7-0, 2026-12-07: "C20/C21 need the ship" sat in Needs you, Ship never ran).
    """
    rows = parse_live(report)
    deferred = [str(row["note"]) for row in rows if row["deferred"]]
    found = verdict(rows, criteria)
    return bool(deferred) and not found.open and all(AFTER_SHIP.search(note) for note in deferred)


def revive_ship_wait(st: RunState, run_dir: Path) -> bool:
    """Settle a live check parked in Needs you on a ship wait again, no turn; True when it did (T2684)."""
    report_file = run_dir / "live_check.md"
    if st.stage != "live_check" or st.last_tag != "A" or not report_file.is_file():
        return False
    plan = run_dir / "plan.md"
    criteria = parse_criteria(plan.read_text(encoding="utf-8")) if plan.is_file() else []
    report = report_file.read_text(encoding="utf-8")
    if not criteria or not ship_wait(report, criteria):
        return False
    st.last_tag, st.error, st.assignee = None, None, "claude"
    st.extra.pop("waiting_phone", None)
    (run_dir / "phone_ready.json").unlink(missing_ok=True)  # phone.READY; phone imports nothing from here
    st.live_check = {**(st.live_check or {}), "report_md": report}
    st.extra["resettle"] = True
    return True


def _report(st: RunState) -> str:
    return str((st.live_check or {}).get("report_md", ""))


def rejudgeable(st: RunState) -> bool:
    """Return True for a run the judge failed at live_check whose stored report has a done criterion."""
    judged = st.stage == "failed" and st.extra.get("failed_stage") == "live_check"
    if not judged or not any(mark in (st.error or "") for mark in JUDGED):
        return False
    return _has_done(_report(st))


def _has_done(report: str) -> bool:
    return any(row["done"] and not row["deferred"] for row in parse_live(report))
