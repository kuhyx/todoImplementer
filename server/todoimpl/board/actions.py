"""Buttons per card: listed enabled only when they can succeed now, else disabled with the missing thing."""

from __future__ import annotations

import shlex
import time
from typing import TYPE_CHECKING

from todoimpl import effortpick, modelpick, runoverride
from todoimpl.runner.freeok import may_go_free
from todoimpl.term import madefiles, opener
from todoimpl.term.effort import effort_of
from todoimpl.term.host import attach_command

from . import prioaction
from .button import Action
from .needs import needs
from .norepo import is_yours
from .parts import kuhys
from .precheck import NO_DONE, note_block
from .reopened import can
from .status import MANUAL_STAGE, REOPENED, TERM, TERM_STAGE, Status
from .types import MANUAL_REASON, fmt_when

if TYPE_CHECKING:
    from .state import RunState
    from .types import Limit, TaskLike

FINAL_STAGES = ("shipped", "cancelled", MANUAL_STAGE)
DONE = (Status.DONE, Status.DONE_MANUALLY)
PRESTART = (Status.BACKLOG, Status.CANCELLED, Status.YOURS)  # Start or Restart: a pick waits for it (T2478)
WONT = (Status.BACKLOG, Status.CANCELLED, Status.YOURS, Status.NEEDS_YOU)  # no turn runs: Won't do drops it
# Done manually waits until the session stops and thinks about nothing (kuhy, 2026-12-16: '"DONE" button should
# only be clickable once session itself stops and it is NOT thinking about anything at all').
WORKING_WHY = "Claude is still working: Done waits until it stops"
DONE_WHY = {Status.SHIPPING: "shipping cannot be stopped", Status.WORKING: WORKING_WHY}


def _missing(repo_missing: str | None, block: str | None) -> str | None:
    """Return the reason a (re)start cannot succeed: the repo is not on disk, else the launch block."""
    return f"repo {repo_missing} not found" if repo_missing else block


def _start_block(
    task: TaskLike, block: str | None, repo_missing: str | None, *, first: bool = True, ran: bool = False
) -> str | None:
    """Return why a start cannot succeed: no repo, no checkout, the note check (first starts), the launch.

    A repo-less note that already ran (an errand session kuhy cancelled, 0a14297a-0) starts through triage
    again, as on its first Start (DOCS-triage.md).
    """
    if is_yours(task) and not ran:
        return "note has no repo"
    if repo_missing:
        return _missing(repo_missing, block)
    return (note_block(task) if first else None) or block


def _gate(label: str, action_id: str, reason: str | None, *, confirm: bool = False) -> Action:
    """Return the action, disabled with `reason` when one is given."""
    return Action(action_id, label, reason is None, reason, confirm)


def launch_block(limit: Limit, now: float, *, free: bool = False) -> str | None:
    """Return why a Claude session cannot be launched right now (the usage limit), else None; no run cap.

    `free`: the card may go on the free models (`runner/freeok.py`, T2531), so the limit blocks nothing.
    """
    if limit.holds and not free:
        when = f" until {fmt_when(limit.until, now)}" if limit.until is not None else ""
        return f"usage limit{when}" + (f"; {limit.credits.text}" if limit.credits.enabled else "")
    return None


def actions(  # noqa: PLR0913 - the signature of the interface plus keyword-only context
    task: TaskLike,
    run: RunState | None,
    status: Status,
    limit: Limit,
    *,
    repo_missing: str | None = None,
    now: float | None = None,
    pin: str | None = None,
    effort: str | None = None,
    usual: runoverride.Override = runoverride.OFF,
) -> list[Action]:
    """Return the buttons of a card in display order, each enabled only if it can succeed now.

    `pin` is the model kuhy picked before Start (`runner/prepin.py`), `effort` the level (`effortpick`).
    `usual` is his temporary default for every card (`runoverride`): an unpinned card's pickers press it.
    """
    clock = time.time() if now is None else now
    parts = [p.body for p in getattr(task, "parts", ()) if p.actionable]  # T2622: tickets live in parts
    free = limit.holds and may_go_free(task.repo, "\n".join([task.body or "", *parts]))
    block = launch_block(limit, clock, free=free)
    out = _primary(task, run, status, block, repo_missing)
    if any(a.id == "start" and a.reason == NO_DONE for a in out):  # the missing thing's own input (56478566)
        out.append(Action("done-when", "Done when"))
    again = run is not None and bool(run.extra.get(REOPENED)) and task.status == "done"
    if status in WONT and not again:  # T2045: abandons every note behind the card; a reopened one's are done
        out.append(Action("wont", "Won't do", confirm=True))
    if status not in DONE:  # T2064: kuhy did it himself; the one thing a push in flight cannot take
        why = DONE_WHY.get(status)  # one tap, no hold or second click (kuhy, 2026-12-22, 21b9c44a-0)
        out.append(Action("done-manually", "Done manually", why is None, why))
    if run is not None and status in DONE and can(run):
        out.append(Action("send", "Send to Claude"))  # it opens the card again (runner/reopen.py)
    if run is not None and status not in DONE:
        out += _session(run, status) + _model(run, status, usual)
    out += _prestart(out, run, status, pin, effort, usual) + prioaction.action(task, status)
    if run is not None and run.lesson and run.lesson.get("state") == "drafted":
        out.append(Action("lesson-approve", "Approve lesson"))
    return out + _made(run)


def _made(run: RunState | None) -> list[Action]:
    """Return Open and Open folder for the file its session made (term/madefiles.py), on a done card too."""
    path = run.extra.get("made") if run is not None else None
    if not isinstance(path, str):
        return []
    why = madefiles.reason(path)
    return [
        Action("open-file", "Open", why is None, why, value=path),
        Action("open-folder", "Open folder", why is None, why, value=path),
    ]


def _primary(  # noqa: PLR0911 - one branch per status keeps the table readable
    task: TaskLike,
    run: RunState | None,
    status: Status,
    block: str | None,
    repo_missing: str | None,
) -> list[Action]:
    """Return the status-specific buttons (start, spec, ship, cancel)."""
    cancel = Action("cancel", "Cancel", confirm=True)
    if status == Status.YOURS and kuhys(task.title, getattr(task, "parts", ())):
        return [Action("start", "Start", enabled=False, reason=MANUAL_REASON)]
    if status == Status.YOURS and run is None and is_yours(task):  # T2092: kuhy can start any note
        reason = note_block(task) or block  # a repo-less note starts through triage (DOCS-triage.md)
        return [Action("start", "Start", reason is None, reason)]
    if status in (Status.BACKLOG, Status.CANCELLED):
        label = "Restart" if status == Status.CANCELLED else "Start"
        reason = _start_block(task, block, repo_missing, first=status == Status.BACKLOG, ran=run is not None)
        return [Action("start", label, reason is None, reason)]
    if status in (Status.QUEUED, Status.WORKING):
        return [cancel]
    if status == Status.SHIPPING:
        return [Action("cancel", "Cancel", enabled=False, reason="shipping cannot be cancelled")]
    if status in (Status.PAUSED_LIMIT, Status.FINISHED):
        return [cancel]
    if status == Status.WAITING_PHONE_UPDATE:  # Retry deploys now, the phone watcher does it when it attaches
        return [_gate("Retry", "start", _missing(repo_missing, block)), cancel]
    if status == Status.NEEDS_YOU and run is not None:
        return _needs_you(run, block, repo_missing, cancel)
    return []


def _needs_you(run: RunState, block: str | None, repo_missing: str | None, cancel: Action) -> list[Action]:
    """Return the buttons that answer the kind of need.

    Answers and Spec OK only store a decision; the turn they release waits in the queue through a usage limit,
    so the limit never disables them.
    """
    kind = needs(run).kind
    if kind == "spec_questions":
        waiting = len(run.open_questions())
        return [
            Action("spec-answers", "Send answers"),
            _gate("Spec OK", "spec-ok", f"{waiting} question(s) still unanswered"),
            cancel,
        ]
    if kind == "spec_ok":
        return [Action("spec-ok", "Spec OK"), cancel]
    if kind == "handed_to_you":
        return [_gate("Hand back to Claude", "start", _missing(repo_missing, block)), cancel]
    if kind == "permission":
        return _permission(run, block, cancel)
    if kind in ("run_failed", "checks_failed"):
        return [_gate("Retry", "start", _missing(repo_missing, block)), cancel]
    return [cancel]


def _permission(run: RunState, block: str | None, cancel: Action) -> list[Action]:
    """Go runs the one-liner and reruns; Copy and Done-rerun cover a terminal command; no command = Retry."""
    if run.stage == TERM_STAGE:  # the prompt in its pane; `value` names the command he sees (term/asking.py)
        ask = str((run.extra.get(TERM) or {}).get("ask") or "")
        return [Action("allow", "Allow", value=ask), Action("deny", "Deny", value=ask), cancel]
    perm = run.extra.get("permission")
    perm = perm if isinstance(perm, dict) else {}
    command = perm.get("command")
    if not command:
        return [_gate("Retry", "start", block), cancel]
    tty = bool(perm.get("tty"))
    go = _gate("Go", "go", "needs a terminal: copy it" if tty else block)
    return [go, Action("copy-fix", "Copy", value=command), _gate("Done, rerun", "rerun", block), cancel]


def _session(run: RunState, status: Status) -> list[Action]:
    """Return Send to Claude and copy-resume, which depend on the session.

    Send takes a note on every open card, session or not (T2528): it waits in the inbox
    for the next turn, a usage limit included.
    """
    out: list[Action] = []
    if run.stage not in FINAL_STAGES and status != Status.YOURS:
        out.append(_gate("Send to Claude", "send", None))
    if run.stage == TERM_STAGE:  # its own tmux session: attach to it (DOCS-term.md)
        shown = opener.display() is not None
        out.append(_gate("Open in terminal", "open", None if shown else opener.NO_DISPLAY))
        out.append(Action("copy-resume", "Copy attach command", value=attach_command(run.task_id)))
    elif run.session_id:
        out.append(_resume(run))
    return out


def current_model(run: RunState, usual: str | None = None) -> str | None:
    """Return the picker id of kuhy's pin, else of his temporary default, else of the latest turn's model."""
    model = run.extra.get(modelpick.PIN) or usual or run.extra.get("last_model")
    return modelpick.resolve(model) if isinstance(model, str) and model else None


def _model(run: RunState, status: Status, usual: runoverride.Override) -> list[Action]:
    """Return the model and effort pickers (modelswitch): they press what the card runs on; a pick switches it."""
    if run.stage in FINAL_STAGES or status == Status.YOURS:
        return []
    why = "shipping is in progress" if status == Status.SHIPPING else None
    value = current_model(run, usual.model) or modelpick.default_model()
    choices = tuple(modelpick.choices(usual.model))
    model = Action("model", "Model", why is None, why, value=value, choices=choices)
    return [model, _effort(effortpick.pinned(run), value, usual.effort, why)]


def _effort(pinned: str | None, model: str, override: str | None, why: str | None = None) -> Action:
    """Return the effort picker: the pinned level, else his temporary default, else what his settings give `model`."""
    usual = override or effort_of(model)
    value = pinned or (usual if usual in effortpick.LEVELS else effortpick.FALLBACK)
    return Action("effort", "Effort", why is None, why, value=value, choices=tuple(effortpick.choices(usual)))


def _prestart(out: list[Action], run: RunState | None, status: Status, pin: str | None,
              effort: str | None, usual: runoverride.Override) -> list[Action]:  # fmt: skip
    """Return the pickers beside Start or Restart: a pick only saves what Start runs on.

    They show while Start is refused too (a usage limit, a missing done line): kuhy saw the bar's "Model: done"
    and no picker once Start went dashed (b5c887e4-0). Only kuhy's own manual work has none.
    """
    start = next((a for a in out if a.id == "start"), None)
    if status not in PRESTART or start is None or start.reason == MANUAL_REASON or any(a.id == "model" for a in out):
        return []
    saved = run.extra.get(modelpick.PIN) if run is not None else None
    value = modelpick.resolve(saved if isinstance(saved, str) and saved else pin or modelpick.default_model())
    model = Action("model", "Model", value=value, choices=tuple(modelpick.choices(usual.model)))
    return [model, _effort(effortpick.pinned(run) or effort, value, usual.effort)]


def _resume(run: RunState) -> Action:
    """Return the copy-resume button carrying `cd <worktree> && claude --resume <id>`."""
    if not run.worktree:
        return Action("copy-resume", "Copy resume command", enabled=False, reason="no worktree yet")
    value = f"cd {shlex.quote(run.worktree)} && claude --resume {shlex.quote(run.session_id or '')}"
    return Action("copy-resume", "Copy resume command", value=value)
