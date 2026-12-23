"""How much of the work ran without kuhy: four metrics over all run dirs and per ISO week.

Higher is better for `done_unassisted`; lower is better (target 0) for the other three.
"""

from __future__ import annotations

import os
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from todoimpl.board.parse import StateError
from todoimpl.board.state import RunState, peek
from todoimpl.runner.live import verdict
from todoimpl.runner.parsing import parse_criteria, parse_live
from todoimpl.usage.asks import is_permission_ask, turns
from todoimpl.usage.interventions import UNCOUNTED, legacy, recorded

if TYPE_CHECKING:
    from pathlib import Path

REACHED_GATE = ("gate", "shipping", "shipped")
SETTLED = ("checks", *REACHED_GATE)
COUNTS = ("permission_asks", "questions_asked", "criteria_failed")


def week_of(epoch: float) -> str:
    """ISO week label such as `2026-W45`, in local time."""
    year, week, _ = datetime.fromtimestamp(epoch).astimezone().isocalendar()
    return f"{year}-W{week:02d}"


@dataclass
class Tally:
    """Weekly numbers summed over every card."""

    finished: Counter[str] = field(default_factory=Counter)
    unassisted: Counter[str] = field(default_factory=Counter)
    counts: dict[str, Counter[str]] = field(default_factory=lambda: {name: Counter() for name in COUNTS})
    cards: int = 0
    backfilled: int = 0

    def add(self, name: str, epoch: float, amount: int) -> None:
        """Add `amount` to the metric's week (an amount of 0 still opens the week)."""
        self.counts[name][week_of(epoch)] += amount

    def merge(self, other: Tally) -> None:
        """Add one card's numbers."""
        self.cards += other.cards
        self.backfilled += other.backfilled
        self.finished.update(other.finished)
        self.unassisted.update(other.unassisted)
        for name in COUNTS:
            self.counts[name].update(other.counts[name])


# A card's numbers for as long as its files are the same. Its dir's own mtime moves with every new file and
# every state.json (`state.save` replaces it); the files written in place are stamped one by one.
_CARDS: dict[str, tuple[tuple[int, ...], Tally]] = {}
IN_PLACE = ("interventions.jsonl", "events.jsonl", "plan.md", "live_check.md")


def _stamp(directory: str) -> tuple[int, ...]:
    stamp = [os.stat(directory).st_mtime_ns]  # noqa: PTH116 - no Path per file, 330 cards each 10 s
    for name in IN_PLACE:
        try:
            st = os.stat(f"{directory}/{name}")  # noqa: PTH116
        except OSError:
            stamp.append(0)
        else:
            stamp += (st.st_mtime_ns, st.st_size)
    return tuple(stamp)


def _card(directory: Path) -> Tally | None:
    """Return one card's tally, read again only when a file of the card changed; None without a run."""
    path = os.fspath(directory)
    try:
        stamp = _stamp(path)
        hit = _CARDS.get(path)
        if hit is None or hit[0] != stamp:
            state = peek(directory)
            if state is None:
                return None
            tally = Tally()
            _tally_card(tally, directory, state)
            hit = _CARDS[path] = (stamp, tally)
    except StateError, FileNotFoundError:
        return None
    return hit[1]


def _finished_at(state: RunState) -> float | None:
    gate_failed = state.stage == "failed" and state.extra.get("failed_stage") in ("gate", "shipping")
    if state.stage not in REACHED_GATE and not gate_failed:
        return None
    pushed = (state.ship or {}).get("pushed_at")
    return float(pushed) if isinstance(pushed, int | float) else state.updated


def _criteria(directory: Path, state: RunState) -> tuple[float, int] | None:
    """(epoch, open + deferred criteria) of the card's live check, None while it is not settled."""
    report_file = directory / "live_check.md"
    at = report_file.stat().st_mtime if report_file.exists() else state.updated
    partial = state.extra.get("partial")
    if isinstance(partial, dict):
        return at, len(partial.get("open", [])) + len(partial.get("deferred", []))
    report = (state.live_check or {}).get("report_md")
    failed_live = state.stage == "failed" and state.extra.get("failed_stage") == "live_check"
    if not isinstance(report, str) or not (state.stage in SETTLED or failed_live):
        return None
    plan = directory / "plan.md"
    criteria = parse_criteria(plan.read_text(encoding="utf-8", errors="replace") if plan.exists() else "")
    found = verdict(parse_live(report), criteria)
    return at, len(found.open) + len(found.deferred)


def _tally_card(tally: Tally, directory: Path, state: RunState) -> None:
    tally.cards += 1
    rows, found = recorded(directory), turns(directory)
    traces = False
    if rows is None:
        tally.backfilled += 1
        rows, traces = legacy(directory, state), any(turn.tag in ("Q", "A") for turn in found)
    assisted = traces or any(kind not in UNCOUNTED for _, kind in rows)
    if (finished_at := _finished_at(state)) is not None:
        tally.finished[week_of(finished_at)] += 1
        tally.unassisted[week_of(finished_at)] += 0 if assisted else 1
    last_counted = False
    for turn in found:
        last_counted = turn.tag == "A" and turn.ask is not None and is_permission_ask(turn.ask)
        if last_counted:
            tally.add("permission_asks", turn.at, 1)
        if turn.tag == "Q" and turn.role != "spec":
            tally.add("questions_asked", turn.at, turn.questions)
    if state.extra.get("permission") and not last_counted:  # the stored block, whatever the ask's wording
        tally.add("permission_asks", state.updated, 1)
    if state.spec_questions:
        tally.add("questions_asked", state.started_at or state.updated, len(state.spec_questions))
    if (live := _criteria(directory, state)) is not None:
        tally.add("criteria_failed", *live)


def _weekly(counter: Counter[str]) -> list[dict[str, Any]]:
    return [{"week": week, "value": counter[week]} for week in sorted(counter)]


def autonomy_summary(root: Path) -> dict[str, Any]:
    """Build the `autonomy` block of GET /api/usage (see contracts/autonomy.schema.json)."""
    tally = Tally()
    for directory in sorted(root.glob("*/")):
        if (card := _card(directory)) is not None:
            tally.merge(card)
    done, finished = sum(tally.unassisted.values()), sum(tally.finished.values())
    out: dict[str, Any] = {
        "done_unassisted": {
            "value": round(100 * done / finished, 1) if finished else None,
            "count": done,
            "finished": finished,
            "target": 100,
            "direction": "up",
            "weekly": [
                {
                    "week": week,
                    "value": round(100 * tally.unassisted[week] / tally.finished[week], 1),
                    "count": tally.unassisted[week],
                    "finished": tally.finished[week],
                }
                for week in sorted(tally.finished)
            ],
        },
    }
    for name in COUNTS:
        out[name] = {
            "value": sum(tally.counts[name].values()),
            "target": 0,
            "direction": "down",
            "weekly": _weekly(tally.counts[name]),
        }
    return {**out, "cards": tally.cards, "backfilled": tally.backfilled}
