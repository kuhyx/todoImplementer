"""Keep a card's live session on the model and effort it should run on now (`runoverride`, 4789e9db-0).

`<run dir>/run-on.json` holds the `[model, effort]` the session was last given (null = his settings decide). A file
of its own, not `state.extra`: a Send holds no lock and saves no state. When kuhy's temporary default starts, ends
or runs out, the next message to a session at rest is preceded by `/model` and `/effort`. Never mid-turn and never
at a dialog, where the keys would land in the wrong place, nor behind a draft of kuhy's; that session switches at a
later message. `<run dir>/run-on.repl` marks a session on the credit REPL, whose usual model is the credits' one.
"""

from __future__ import annotations

import re
import time
from typing import TYPE_CHECKING, Final

from todoimpl import effortpick, modelpick, runoverride
from todoimpl.credits import setting
from todoimpl.runner.files import read_json, write_json

from . import host, inputbox, keys, status
from .effort import effort_of

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState

FILE: Final = "run-on.json"
REPL: Final = "run-on.repl"
REST: Final = frozenset({"finished", "needs"})  # `status` kinds whose prompt is empty and takes a command


def note(run_dir: Path, model: str | None, effort: str | None) -> None:
    """Remember what the card's session was just started on, or switched to."""
    write_json(run_dir / FILE, [model, effort], durable=False)


def started(run_dir: Path, model: str | None, effort: str | None, *, repl: bool = False) -> None:
    """Remember what a new session starts on, and whether it is the credit REPL."""
    note(run_dir, model, effort)
    if repl:
        (run_dir / REPL).touch()
    else:
        (run_dir / REPL).unlink(missing_ok=True)


def given(st: RunState, run_dir: Path) -> tuple[str | None, str | None]:
    """Return what the session was last given; one from before this file runs on the card's own pins."""
    saved = read_json(run_dir / FILE)
    if isinstance(saved, list) and len(saved) == 2:  # noqa: PLR2004
        return saved[0], saved[1]
    return runoverride.model_pin(st), effortpick.pinned(st)


def _usual(run_dir: Path) -> str | None:
    """Return the model a session with no `--model` starts on: the credits' one on the REPL, else his settings'."""
    return setting.model() if (run_dir / REPL).exists() else keys.default_model()


def model_word(run_dir: Path, model: str | None) -> str:
    """Return what `/model` is typed with; None = the session's usual model, else Claude Code's own."""
    return model or _usual(run_dir) or modelpick.DEFAULT


def effort_word(run_dir: Path, model: str | None, effort: str | None) -> str:
    """Return what `/effort` is typed with; None = the level his settings give the model the session is on."""
    if effort:
        return effort
    name = model or _usual(run_dir)  # his settings name an alias ("opus[1m]"); the levels are kept by id
    found = effort_of(modelpick.resolve(re.sub(r"\[.*\]$", "", name)) if name else None)
    return found or effortpick.FALLBACK


def follow(st: RunState, run_dir: Path, card: str) -> None:
    """Switch a live session at rest to what the card runs on now; nothing when it is on it already."""
    model, effort = runoverride.runs_on(st)
    had = given(st, run_dir)
    if had == (model, effort):
        return
    if status.read(run_dir, alive=True, now=time.time(), screen=lambda: host.screen(card)).kind not in REST:
        return
    if not (run_dir / REPL).exists() and not inputbox.ready(card):  # a dialog, or a draft of his
        return
    if model != had[0]:
        keys.model(card, model_word(run_dir, model))
    if model != had[0] or effort != had[1]:  # a level belongs to its model
        keys.effort(card, effort_word(run_dir, model, effort))
    note(run_dir, model, effort)
