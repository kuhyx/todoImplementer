"""kuhy's own cards meet no board hold, only the plan limit (kuhy 2026-12-14, DOCS-tracking-allowance.md)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from todoimpl.board.state import RunState
from todoimpl.credits import route
from todoimpl.repotask import files
from todoimpl.runner import chain
from todoimpl.usage import hold

if TYPE_CHECKING:
    from pathlib import Path

NOW = 1_797_000_000.0
EARLY = NOW + 6.5 * 86400  # day 1 of the window: the allowance is 19 %


def _card(root: Path, card: str, by: str) -> RunState:
    run = root / card
    run.mkdir(parents=True)
    (run / files.PRIORITY).write_text(json.dumps({"priority": "high"}))
    files.mark_own(run, by)
    return RunState(card, "implement", repo="kuhyx/tutor")


def test_an_own_card_runs_over_the_daily_allowance(tmp_path: Path) -> None:
    hold.observe(tmp_path, 0.59, EARLY, NOW)
    assert hold.level(tmp_path, NOW) == hold.ALLOWANCE
    st = _card(tmp_path, "7ea3770e-0", "kuhy")
    assert files.own(tmp_path / st.task_id)
    assert not hold.soft(tmp_path, NOW, "high", own=True)
    assert chain.choose(tmp_path, NOW, st).route == route.PLAN


def test_a_claude_made_card_still_waits_on_the_allowance(tmp_path: Path) -> None:
    hold.observe(tmp_path, 0.59, EARLY, NOW)
    st = _card(tmp_path, "aaaa0001-0", "claude")
    assert not files.own(tmp_path / st.task_id)
    assert chain.choose(tmp_path, NOW, st).route is None


def test_an_own_card_runs_over_the_reserve(tmp_path: Path) -> None:
    hold.observe(tmp_path, 0.96, EARLY, NOW)
    assert hold.level(tmp_path, NOW) == hold.ALL
    st = _card(tmp_path, "7ea3770e-0", "kuhy")
    assert chain.choose(tmp_path, NOW, st).route == route.PLAN


def test_a_card_with_no_mark_is_not_own(tmp_path: Path) -> None:
    (tmp_path / "c").mkdir()
    assert not files.own(tmp_path / "c")
