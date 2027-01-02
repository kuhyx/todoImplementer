"""kuhy's temporary default: one model and effort for ALL cards, automatic ones too, until a time he picks.

kuhy (2026-12-24, 4789e9db-0): "add an option to temporarily override default model and effort level for ALL
tasks including automatic ones". It replaces the default, so a card's own pin (`modelpick.PIN`, `effortpick.PIN`)
still wins, and without either his `~/.claude/settings.json` decides, as in his terminal.

Kept in the settings file (`credits/setting.py`) as `run_override` = `{"model", "effort", "until"}`; each may be
null: that half is not overridden, or it lasts until he turns it off. Past `until` it reads as off, so nothing has
to run at that moment. Every start and resume of a card's session asks `runs_on`. A live session is told when the
board next sends it a message (`term/runon.py`): typed at any other time, the Enter could answer an open dialog.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from todoimpl import atomic, effortpick, modelpick, runpush
from todoimpl.credits import setting
from todoimpl.term.effort import effort_of

if TYPE_CHECKING:
    from todoimpl.board.state import RunState

KEY: Final = "run_override"
HOUR: Final = 3600.0
MAX_HOURS: Final = 24 * 365


@dataclass(frozen=True)
class Override:
    """The default while it is on; None = that half is his usual one."""

    model: str | None = None
    effort: str | None = None
    until: float | None = None


OFF: Final = Override()


def read(now: float | None = None) -> Override:
    """Return the override in force: the one he set, else a planned push (`runpush`), else `OFF`."""
    now = time.time() if now is None else now
    if (own := _own(now)) != OFF:
        return own
    push = runpush.current(now)
    return OFF if push is None or push[:2] == (None, None) else Override(*push)


def _own(now: float) -> Override:
    """Return the override he set; `OFF` when there is none, it is over, or the file holds nonsense."""
    saved = setting.read().get(KEY)
    if not isinstance(saved, dict):
        return OFF
    model, effort, until = saved.get("model"), saved.get("effort"), saved.get("until")
    if until is not None:
        if isinstance(until, bool) or not isinstance(until, int | float):
            return OFF  # a broken end must not make it last forever
        if now >= until:
            return OFF
    model = (
        modelpick.resolve(model)
        if isinstance(model, str) and model != modelpick.DEFAULT and modelpick.known(model)
        else None
    )
    found = Override(model, effort if effort in effortpick.LEVELS else None, until)
    return found if found.model or found.effort else OFF


def problem(body: Any) -> str | None:  # noqa: ANN401 - parsed JSON
    """Return what is wrong with a posted `{model, effort, hours}`, None when it is valid."""
    if not isinstance(body, dict) or not {"model", "effort"} <= set(body) <= {"model", "effort", "hours"}:
        return "body must be {model, effort} and hours unless it has no end"
    if not isinstance(body["model"], str) or not modelpick.known(body["model"]):
        return f"model must be one of {', '.join(modelpick.ids())}"
    if body["effort"] not in effortpick.IDS:
        return f"effort must be one of {', '.join(effortpick.IDS)}"
    hours = body.get("hours")  # the phone leaves a null out: RTDB keeps none
    if hours is None:
        return None
    number = isinstance(hours, int | float) and not isinstance(hours, bool)
    return None if number and 0 < hours <= MAX_HOURS else f"hours must be null or a number up to {MAX_HOURS}"


def save(model: str, effort: str, hours: float | None, now: float) -> None:
    """Store a valid pick, keeping the file's other keys; `default` for both turns it off, a running push too."""
    runpush.drop(now)
    data = {k: v for k, v in setting.read().items() if k != KEY}
    if model != modelpick.DEFAULT or effort != effortpick.DEFAULT:
        data[KEY] = {
            "model": None if model == modelpick.DEFAULT else modelpick.resolve(model),
            "effort": None if effort == effortpick.DEFAULT else effort,
            "until": None if hours is None else now + hours * HOUR,
        }
    atomic.write_text(setting.settings_path(), json.dumps(data, indent=2) + "\n")


def _usual() -> dict[str, str]:
    """Return what a card runs on with no pick at all: his settings' model (left out when they name none) and effort."""
    name = (runpush.his_model() or modelpick.DEFAULT).split("[")[0]  # his settings may say "opus[1m]"
    if name == modelpick.DEFAULT:
        return {"effort": _usual_effort(None)}
    model = modelpick.resolve(name)
    return {"model": modelpick.label_of(model), "effort": _usual_effort(model)}


def _usual_effort(model: str | None) -> str:
    """Return the level his settings give a session of `model`."""
    level = effort_of(model)
    return level if level in effortpick.LEVELS else effortpick.FALLBACK


def view(now: float) -> dict[str, Any]:
    """Return the board's `run_override`: what is on, what usual means now, and what he can pick."""
    on = read(now)
    return {
        "model": on.model, "effort": on.effort, "until": on.until,
        "usual": _usual(),
        "models": [{"id": m.id, "label": m.label, "effort": _usual_effort(m.id)} for m in modelpick.models()],
        "efforts": [{"id": level, "label": level} for level in effortpick.LEVELS],
    }  # fmt: skip


def model_pin(st: RunState) -> str | None:
    """Return the model kuhy picked for the card itself, None when he picked none."""
    pin = st.extra.get(modelpick.PIN)
    if not isinstance(pin, str) or not pin or pin == modelpick.DEFAULT:
        return None
    return modelpick.resolve(pin)  # an old pin (claude-opus-5-5) runs its family's newest


def runs_on(st: RunState, now: float | None = None) -> tuple[str | None, str | None]:
    """Return the card's model and effort: its own pins, else the override; None = his settings decide."""
    on = read(now)
    return model_pin(st) or on.model, effortpick.pinned(st) or on.effort
