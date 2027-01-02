"""A planned temporary default: from a set time every card runs on at least this model and effort, up to a goal.

kuhy (2026-12-24): "try to reach 50% weekly limit before the cutoff, in order to do that lets set up a default model
to be at least opus 5.6 on at least xhigh effort during that time, after that it should cool down and move back to
default models/setup". The holiday offer counts usage half until 2027-01-04 01:00 CET.

Kept in the settings file as `run_push` = `{"from", "until", "model", "effort", "goal"}` (epochs; `goal` is a share
of the plan week). `runoverride.read` asks `current`, so it reaches cards the way his own override does. It is over
at `until` or once the week that runs past `until` has used `goal` (`observe`, fed by the limit probe, which then
writes `reached`). His own override goes before it, and a pick in the sheet while it runs drops it.
"""

from __future__ import annotations

import json
from typing import Any, Final

from todoimpl import atomic, effortpick, modelfeed, modelpick
from todoimpl.credits import setting
from todoimpl.term import effort as usual

KEY: Final = "run_push"
REACHED: Final = "reached"


def _number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _saved() -> dict[str, Any] | None:
    """Return the stored push, None when there is none, it is broken or its goal was reached."""
    push = setting.read().get(KEY)
    if not isinstance(push, dict) or push.get(REACHED) is not None:
        return None
    if not all(_number(push.get(k)) for k in ("from", "until", "goal")):
        return None
    model = push.get("model")
    if not isinstance(model, str) or not modelpick.known(model) or push.get("effort") not in effortpick.LEVELS:
        return None
    return push


def _write(push: dict[str, Any] | None) -> None:
    data = {k: v for k, v in setting.read().items() if k != KEY}
    if push is not None:
        data[KEY] = push
    atomic.write_text(setting.settings_path(), json.dumps(data, indent=2) + "\n")


def plan(start: float, until: float, model: str, effort: str, goal: float) -> None:
    """Store a push; ValueError when it could never run."""
    push = {"from": start, "until": until, "model": modelpick.resolve(model), "effort": effort, "goal": goal}
    known = modelpick.known(push["model"]) and push["model"] != modelpick.DEFAULT and effort in effortpick.LEVELS
    if not (known and start < until and 0 < goal <= 1):
        raise ValueError(push)
    _write(push)


def _family(model: str) -> int:
    """Return the model's place in the picker's order, biggest first; an unknown one is last."""
    name = modelpick.resolve(model.split("[")[0])  # his settings may say "opus[1m]"
    return next((i for i, family in enumerate(modelfeed.FAMILIES) if family in name), len(modelfeed.FAMILIES))


def his_model() -> str | None:
    """Return the model his Claude Code settings give a session, None when they name none."""
    try:
        model = json.loads(usual.settings_path().read_text(encoding="utf-8")).get("model")
    except (OSError, ValueError, AttributeError):
        return None
    return model if isinstance(model, str) and model else None


def current(now: float) -> tuple[str | None, str | None, float] | None:
    """Return (model, effort, until) while the push runs, else None; "at least": a half his settings beat is None."""
    push = _saved()
    if push is None or not push["from"] <= now < push["until"]:
        return None
    model, effort = modelpick.resolve(push["model"]), push["effort"]
    his = his_model()
    bigger = his is not None and _family(his) < _family(model)
    level = usual.effort_of(modelpick.resolve(his.split("[")[0]) if bigger and his else model)
    higher = level in effortpick.LEVELS and effortpick.LEVELS.index(level) > effortpick.LEVELS.index(effort)
    return None if bigger else model, None if higher else effort, push["until"]


def observe(used: float, resets_at: float, now: float) -> None:
    """End a running push once its week has used the goal; a reading of the week before does not count."""
    push = _saved()
    if push is None or not push["from"] <= now < push["until"] or resets_at <= push["until"]:
        return
    if used >= push["goal"]:
        _write({**push, REACHED: now})


def drop(now: float) -> None:
    """Forget a running push (he picked something else); one that is still to come stays."""
    if current(now) is not None:
        _write(None)
