"""Upstream drift does not spend a check fix (kuhy, 2026-12-12).

The dependency-freshness gate is a moving target: a fix turn bumps what was behind, and by the next check
run a new release (ruff, flutter, a pub package) makes the gate red again. Counted as failed fixes, two such
rounds parked a card in Needs you with nothing for kuhy to do. A red whose freshness findings share none
with the red before it means the last fix worked: that round is refunded, up to `MAX_DRIFT` per run.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

    from todoimpl.board.state import RunState

# `    toolchain:flutter 3.50.2 -> 3.50.3   .github/workflows/app.yml:26` (the gate's "behind latest" lines)
FINDING = re.compile(r"^\s+(\S+:\S+) (\S+) -> (\S+)(?:\s|$)", re.MULTILINE)
SEEN = "drift_seen"
COUNT = "drift_fixes"
MAX_DRIFT = 4


def findings(tails: Iterable[str]) -> set[str]:
    """Return every `<kind:name> <old> -> <new>` freshness finding in the red checks' output."""
    return {f"{m[1]} {m[2]} -> {m[3]}" for tail in tails for m in FINDING.finditer(tail)}


def refund(st: RunState, key: str, tails: Iterable[str]) -> bool:
    """Give back the fix the last red spent when this red is only new drift; True when one was given back.

    Every call records this red's findings, so the next red is compared with this one.
    """
    now = findings(tails)
    prev = set(st.extra.get(SEEN) or ())
    st.extra[SEEN] = sorted(now)
    spent, given = int(st.extra.get(key, 0)), int(st.extra.get(COUNT, 0))
    if not (now and prev) or now & prev or spent == 0 or given >= MAX_DRIFT:
        return False
    st.extra[key], st.extra[COUNT] = spent - 1, given + 1
    return True
