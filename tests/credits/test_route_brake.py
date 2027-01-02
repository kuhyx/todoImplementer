"""The start gate and the hard stop: a reserve per running turn, one at a time near the cap, cut at it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pacefakes import WEEK2, spend
from todoimpl.credits import route, setting

if TYPE_CHECKING:
    from pathlib import Path


def test_the_ledger_cost_is_scaled_to_the_billed_cost_by_the_factor(root: Path) -> None:
    setting.settings_path().write_text('{"credits_monthly_usd": 200, "credits_month_start_day": 1}')
    assert setting.cost_factor() == 1.0  # the ledger matched the Console bill within 1 %
    setting.settings_path().write_text(
        '{"credits_monthly_usd": 200, "credits_month_start_day": 1, "credits_cost_factor": 0.47}'
    )
    spend(root, 200.0, WEEK2 - 3600)  # $94 billed: under the $100 cap
    view = route.view(root, WEEK2)
    assert (view["spent_period_usd"], view["cost_factor"], view["over_cap"]) == (94.0, 0.47, False)
    spend(root, 20.0, WEEK2 - 1800)  # $103.4 billed
    assert route.choose(root, WEEK2).route == route.PLAN
    for bad in (
        '{"credits_cost_factor": 0}',
        '{"credits_cost_factor": "x"}',
        '{"credits_cost_factor": true}',
    ):
        setting.settings_path().write_text(bad)
        assert setting.cost_factor() == 1.0
