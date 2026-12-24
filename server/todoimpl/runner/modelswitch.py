"""kuhy pins a card to a model (a note naming one, or the picker) and its current stage runs again on it.

The pin is `state.extra.model_pin` (`modelpick.PIN`); `turn._launch` gives it to every turn of the card, on
the plan (`--model`) and on the credits (the SDK's `model`), over the role, tier and escalation models.

- A resting card (gate, failed, a spec wait, a retry pause) goes back to work like a note sends it
  (`Scheduler._route`), its stage again on the new model; a queued or limit-paused card just keeps the pin.
- A live drive is stopped, as Cancel stops it, after the click writes `model.json` (the pin and the stage it
  was in): the drive saves the state it loaded, so the pin is written once the drive has ended (`settle`, from
  `Scheduler.after_drive`), the stage is put back and the card queued. The role's session is kept, so the next
  turn resumes it with `--resume <id> --model <pin>` (claude 2.1.328 switches the model of a resumed session).
- Server start settles a `model.json` a restart left (`recover`).
- A card that has not started (Backlog, Cancelled, a repo card between cycles) only saves the pick; its next
  Start runs on it (`prepin`, T2478).
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from todoimpl import modelpick, runoverride
from todoimpl.board import state as store
from todoimpl.term import driver as term_driver
from todoimpl.term import host as term_host
from todoimpl.term import keys as term_keys
from todoimpl.term import runon as term_runon
from todoimpl.term import shellpane as term_shellpane
from todoimpl.term import status as term_status

from . import adopt, prepin, reopen
from .files import read_json, write_json

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState

    from .scheduler import Scheduler

FILE = "model.json"
NO_PICK = ("shipped", "cancelled", "done_manually", "shipping")
QUIET = ("paused_limit",)  # resumes by itself; a new pin is all it needs
CUT = "(runner) kuhy moved this card to {model} mid-turn: go on with this stage where you stopped."
REDO = "(runner) kuhy asked for this stage again on {model}: do its work again on it and report as usual."


def pinned(st: RunState) -> str | None:
    """Return the model the card is pinned to, None when the role and tier rules pick."""
    pin = st.extra.get(modelpick.PIN)
    return modelpick.resolve(pin) if isinstance(pin, str) and pin else None  # an old pin runs the newest


def _pin(st: RunState, model: str) -> None:
    if model == modelpick.DEFAULT:
        st.extra.pop(modelpick.PIN, None)
    else:
        st.extra[modelpick.PIN] = model


def _nudge(st: RunState, model: str, text: str) -> None:
    """Tell the next turn (once) why it runs; `default` names no model."""
    st.extra["nudge"] = text.format(model="the default model" if model == modelpick.DEFAULT else model)


def pick(sched: Scheduler, card: str, model: str, note: str = "") -> None:
    """Pin `card` to `model` (`modelpick.known`; an old id pins its family's newest) and run its current stage again on it.

    `note` is the rest of a note that started with the command (T2221): it waits in the inbox for that turn.
    """
    from .scheduler import RunnerError  # noqa: PLC0415 - scheduler imports this module

    if not modelpick.known(model):
        msg = f"unknown model {model}"
        raise RunnerError(msg, "bad_request")
    model = model if model == modelpick.DEFAULT else modelpick.resolve(model)
    if not note and prepin.resting(store.load(sched.root / card)):
        prepin.check(sched, card)  # the note's read stays outside the lock, as in Scheduler.start
    if note:  # "opus: do X" to a card in Done opens it again
        reopen.back(sched, card)
    with sched._cv:  # noqa: SLF001 - the Scheduler's own lock, as in stopping.done_manually
        if not note and _saved(sched, card, model):
            return
        st = sched._load(card)  # noqa: SLF001
        if st.stage in NO_PICK:
            msg = f"The run is {st.stage}: no turn to switch"
            raise RunnerError(msg, "disabled")
        term = st.stage == term_driver.STAGE
        if term:  # `/model` typed into its session, outside the lock (DOCS-term.md)
            _pin(st, model)
            sched.save(card, st)
        else:
            _rerun(sched, card, st, model, note)
    if term:
        _term_pick(sched, card, st, note)


def _rerun(sched: Scheduler, card: str, st: RunState, model: str, note: str) -> None:
    """Pin the card and run its stage again on `model`, stopping a live drive first. Callers hold the lock."""
    if note:  # before the pin and the queue: the rerun turn drains it like any note of kuhy's
        sched.push_note(card, note)
        shown = {"type": "activity", "at": sched.clock(), "kind": "user", "text": note, "tool": None}
        sched.bus.publish(card, shown)
    if card in sched._active:  # noqa: SLF001
        write_json(sched.root / card / FILE, {"model": model, "stage": st.stage})
        sched.kill(card)  # the drive's cancel ends it; `after_drive` then calls `settle`
        return
    _pin(st, model)
    if card not in sched._queue and st.stage not in QUIET:  # noqa: SLF001
        sched._route(st)  # noqa: SLF001
        _nudge(st, model, REDO)
        sched.enqueue(card)
    sched.save(card, st)


def _term_pick(sched: Scheduler, card: str, st: RunState, note: str) -> None:
    """Switch a terminal card's live session to the pick; an ended one starts on its pin at the next Send.

    `default` is kuhy's temporary default while one is on (`runoverride`).
    """
    from .scheduler import RunnerError  # noqa: PLC0415 - scheduler imports this module

    try:
        if term_host.alive(card) and not term_status.read_term(sched.root / card):
            _restart_fresh(sched, card)
        elif term_host.alive(card) and not term_shellpane.held(card):  # held: the next Send resumes on the pin
            run_dir = sched.root / card
            model, effort = runoverride.runs_on(st)[0], term_runon.given(st, run_dir)[1]
            term_keys.model(card, term_runon.model_word(run_dir, model))
            term_runon.note(run_dir, model, effort)
    except RuntimeError as exc:
        raise RunnerError(str(exc), "conflict") from exc
    if note:
        sched.send(card, note)


def _restart_fresh(sched: Scheduler, card: str) -> None:
    """Start again, on the new pin, a session that never reached its first hook.

    It has done nothing yet, and `/model` typed into it would land in whatever dialog holds it (7d988c9f-0:
    Claude Code's "trust this folder?", whose Enter is "No, exit").
    """
    run_dir = sched.root / card
    st = store.load(run_dir)
    prompt = run_dir / term_host.PROMPT
    if st is None or not prompt.is_file():
        return
    term_host.kill(card)
    model, effort = runoverride.runs_on(st)
    line = term_host.claude_line(prompt, model=model, effort=effort, system=term_driver.system_file(run_dir))
    term_runon.started(run_dir, model, effort)
    term_host.start(card, term_driver.cwd_of(st, run_dir), run_dir, line)


def _saved(sched: Scheduler, card: str, model: str) -> bool:
    """Save a pick on a card that has not started, with nothing queued or run; True when it was one."""
    st = store.load(sched.root / card)
    if not prepin.resting(st) or sched.busy(card):
        return False
    if st is None:
        prepin.save(sched.root / card, model)
    else:
        _pin(st, model)
        sched.save(card, st)
    return True


def settle(sched: Scheduler, card: str) -> bool:
    """Pin the card a live pick stopped, put its stage back and queue it; True when there was one."""
    path = sched.root / card / FILE
    wanted: Any = read_json(path)
    if not isinstance(wanted, dict):
        return False
    path.unlink(missing_ok=True)
    st = store.load(sched.root / card)
    if st is None:
        return False
    _pin(st, str(wanted.get("model")))
    if st.stage == "cancelled" or st.stage not in NO_PICK:  # the cut drive rests at cancelled
        st.stage, st.error = str(wanted.get("stage") or st.stage), None
        _nudge(st, str(wanted.get("model")), CUT)
        sched.enqueue(card)
    sched.save(card, st)
    return True


def overlay(directory: Path, run: RunState) -> RunState:
    """Show a pick the cut drive has not settled: its pin, and its stage, not the cut's `cancelled`."""
    wanted: Any = read_json(directory / FILE)
    if not isinstance(wanted, dict):
        return run
    shown = replace(run, extra=dict(run.extra))
    _pin(shown, str(wanted.get("model")))
    if shown.stage == "cancelled" or shown.stage not in NO_PICK:
        shown.stage = str(wanted.get("stage") or shown.stage)
    return shown


def recover(sched: Scheduler) -> None:
    """At server start: settle every pick a restart interrupted, stopping a recovered drive first."""
    with sched._cv:  # noqa: SLF001
        for flag in sorted(sched.root.glob(f"*/{FILE}")):
            card = flag.parent.name
            if card in sched._active:  # noqa: SLF001
                sched.kill(card)
            else:  # a queued drive would adopt the cut turn and go on on the old model
                adopt.abandon(flag.parent)
                settle(sched, card)
