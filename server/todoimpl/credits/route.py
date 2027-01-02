"""Which route a turn takes: the plan, the free API credits, or neither (the run waits for the limit).

One cheap, network-free decision shared by the engine's queue, the driver, the board and the actions: the
setting, the SDK venv, the key status the monitor cached and the exhausted marker.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from todoimpl.apikey import cache

from . import batchstore, marks, pacing, sdk, setting

if TYPE_CHECKING:
    from pathlib import Path

PLAN = "plan"
CREDITS = "credits"
READY_TEXT = "Turns run on free API credits, paced by week (model {model})."
CAPPED_TEXT = "Free API credits are at this week's cap."
OFF_TEXT = "off"
OFF_BOARD_TEXT = "credits off: {reason}, {when}"
EXHAUSTED_TEXT = "Free API credits exhausted: runs wait until the plan limit resets."


def ready_text() -> str:
    """Return the `ready` text with the model credit turns run on (the setting)."""
    return READY_TEXT.format(model=setting.model())


def off_text() -> str | None:
    """Return "credits off: <reason>, <local time>" while the board's own switch-off holds, else None."""
    held = setting.off()
    if held is None:
        return None
    reason, at = held
    return OFF_BOARD_TEXT.format(reason=reason, when=time.strftime("%Y-%m-%d %H:%M", time.localtime(at)))


def state_of(root: Path, now: float) -> tuple[str, str]:
    """Return (state, text) of the fallback for the contract's `credits` object."""
    if not setting.enabled():
        return "off", off_text() or OFF_TEXT
    if sdk.python() is None:
        return "unavailable", sdk.MISSING
    ok, why = cache.usable()
    if not ok:
        return "unavailable", f"Free API credits unavailable: {why}."
    if marks.exhausted(root, now):
        return "exhausted", EXHAUSTED_TEXT
    return "ready", ready_text()


def view(root: Path, now: float) -> dict[str, Any]:
    """Return the contract's `credits` object: the fallback state, the pace and the route a new turn takes."""
    state, text = state_of(root, now)
    pace = pacing.pace(root, now)
    chosen = choose(root, now)
    return {
        "enabled": setting.enabled(),
        "state": state,
        "off_text": off_text(),
        "text": CAPPED_TEXT if state == "ready" and pace.over_cap else text,
        "route": chosen,
        "period_start": pace.period_start,
        "week": pace.week,
        "monthly_usd": pace.monthly_usd,
        "cap_usd": pace.cap_usd,
        "spent_period_usd": pace.spent_usd,
        "credit_turns_period": pace.turns,
        "remaining_usd": pace.remaining_usd,
        "over_cap": pace.over_cap,
        "running_credit_turns": pace.running,
        "cost_factor": pace.cost_factor,
        "batches": batchstore.view(root, now),
    }


def choose(root: Path, now: float) -> str:
    """Return `CREDITS` while the fallback is ready and the weekly pace has room, else `PLAN`.

    The cap is hard (`pacing.Pace.over_cap`): past it a turn never takes the credits.
    """
    ready = state_of(root, now)[0] == "ready" and not pacing.pace(root, now).over_cap
    return CREDITS if ready else PLAN
