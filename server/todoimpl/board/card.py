"""One board card: the contract's task_card object, built from a note, its run and the computed status."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from todoimpl import modelpick, runoverride
from todoimpl.errors.marks import TOKENOPT, is_tokenopt_run, signatures
from todoimpl.manyrepo import repos_of
from todoimpl.newtask import imagelinks
from todoimpl.repotask import lane, ticketmodel

from . import autorun, cyclefloor
from . import short as shorts
from .actions import actions
from .badges import tier_badges
from .creating import overlay as being_created
from .needs import needs
from .norepo import is_yours
from .partedit import with_edit
from .parts import is_repo_task, is_suggested, kuhys, manual_ask, parts_of, told
from .status import (
    CYCLE_ENDS,
    SHIP_STEP,
    SILENT,
    TERM_STAGE,
    WAITS_FOR,
    Column,
    Status,
    column,
    compute,
    term_kind,
    term_line,
    term_text,
)
from .types import Limit, fmt_when, shown_title, your_steps
from .umbrella import card_view

if TYPE_CHECKING:
    from collections.abc import Callable

    from .short import Short
    from .state import RunState
    from .types import TaskLike


FIX_MINUTES = 5  # kuhy, 2026-11-19: silent past 1 min is suspicious, past 5 min must be fixed (T2198)


@dataclass(frozen=True)
class Context:
    """Everything outside the note and its run that decides a card: live runs, limit, clock."""

    live: frozenset[str] = frozenset()
    limit: Limit = field(default_factory=Limit)
    now: float = 0.0
    repo_missing: Callable[[str | None], str | None] = lambda _repo: None
    activity: Callable[[str], float | None] = lambda _id: None  # a card's last real activity (T2404)
    pin: Callable[[str], str | None] = lambda _id: None  # the model picked before Start (T2478)
    effort: Callable[[str], str | None] = lambda _id: None  # the effort picked before Start (b5c887e4-0)
    short: Short | None = None  # a text's short title (service/shorttitles.py, 1de3f57c-0)
    usual: runoverride.Override = runoverride.OFF  # kuhy's temporary default for every card (4789e9db-0)
    step: Callable[[RunState], dict[str, Any] | None] = lambda _run: None  # its session's step (d169c86d-0)
    creating: frozenset[str] = frozenset()  # cards the triage service is making a repo for (T2529)


def current_line(  # noqa: PLR0911 - one return per status
    status: Status, run: RunState | None, resumes_at: float | None, now: float, *, exhausted: bool = False
) -> str:
    """Return one line on what the task does or waits on (never a second status)."""
    if status == Status.WORKING and run is not None:
        return _silent(run, _working(run), now)
    if status == Status.QUEUED and run is not None:
        return f"waiting to continue {run.stage}"
    if status == Status.PAUSED_LIMIT:
        if exhausted:
            return "free API credits exhausted" + (
                f", resumes {fmt_when(resumes_at, now)}" if resumes_at else ""
            )
        if run is not None and run.stage == "spec" and any(q.answer for q in run.spec_questions):
            when = f"after {fmt_when(resumes_at, now)}" if resumes_at else "when the limit passes"
            return f"answers saved; Claude continues {when}"
        return "paused by the usage limit" + (f", resumes {fmt_when(resumes_at, now)}" if resumes_at else "")
    if status == Status.NEEDS_YOU and run is not None:
        return needs(run).text
    if status == Status.FINISHED and run is not None:  # a terminal session at rest: its last words
        return _finished(run)
    if status == Status.SHIPPING and run is not None and run.extra.get(SHIP_STEP):
        queued = _wait_line(run)  # a check of the ship queued on the build lock (T2185)
        return f"shipping: {run.extra[SHIP_STEP]}" + (f" {queued}" if queued else "")  # the step (T2060)
    return {
        Status.BACKLOG: "cancelled" if run is not None and run.stage == "cancelled" else "not started",
        Status.YOURS: "yours: no repo on this note" if run is None else "assigned to you",
        Status.CANCELLED: "cancelled",
        Status.SHIPPING: "pushing and closing the note",
        Status.WAITING_PHONE_UPDATE: "wait for phone to connect, then update the app",
        Status.DONE: "done",
        Status.DONE_MANUALLY: "done manually",
    }[status]


def step_of(status: Status, run: RunState | None, current: str, ctx: Context) -> dict[str, Any] | None:
    """Return the line of a card in Running: its session's step, else what the card does (d169c86d-0)."""
    if run is None or column(status) != Column.RUNNING:
        return None
    at_work = status == Status.WORKING and run.stage == TERM_STAGE and term_kind(run) == "working"
    return (ctx.step(run) if at_work else None) or {"text": current}


def _finished(run: RunState) -> str:
    """Return the last line of a resting session's reply; an ended one says Send resumes it."""
    if term_kind(run) == "ended":
        return term_line(run) or "the session ended: Send resumes it"
    lines = [line.strip() for line in term_text(run).splitlines() if line.strip()]
    return f"says done: {lines[-1][:300]}" if lines else "says done"


def _working(run: RunState) -> str:
    """Return the stage line; a run waiting to retry says when and why."""
    if run.stage == TERM_STAGE:
        if term_kind(run) in autorun.RESTS or autorun.record(run.extra).get("halted"):
            return _overseen(run)
        return term_line(run) or "working in its terminal session"
    if run.stage == "paused_retry":
        at = time.strftime("%H:%M", time.localtime(run.resume_at or 0))
        return f"retrying at {at}: {run.extra.get('retry_reason', 'a failed turn')}"
    return _wait_line(run) or run.stage


def _overseen(run: RunState) -> str:
    """Return the line of an automatic card whose session rests while the overseer moves it on."""
    rec = autorun.record(run.extra)
    cap, nxt = rec.get("cap"), rec.get("next")
    if isinstance(cap, int | float) and cap > time.time():
        return f"session idle: the day's usage cap is reached, it goes on {time.strftime('%a %H:%M', time.localtime(cap))}"
    if isinstance(nxt, int | float) and nxt > time.time():
        return f"session idle: the overseer sends its next step at {time.strftime('%H:%M', time.localtime(nxt))}"
    return "session idle: the overseer is writing its next step"


def _wait_line(run: RunState) -> str:
    """Return `⏳🔒 <holder> <HH:MM>` or `⏳ <job>` for an idle turn's job or a queued check; else empty."""
    if not isinstance(wait := run.extra.get(WAITS_FOR), dict):
        return ""
    since = wait.get("since")
    at = f" {time.strftime('%H:%M', time.localtime(float(since)))}" if since is not None else ""
    return f"{'⏳🔒' if wait.get('lock') else '⏳'} {wait.get('who', '?')}{at}"


def _silent(run: RunState, line: str, now: float) -> str:
    """Add a silent turn's age in minutes; mark 💀 a dead wait, 🚨 past 5 min with no healthy one."""
    quiet = run.extra.get(SILENT)
    if not isinstance(quiet, dict):
        return line
    age = int((now - float(quiet.get("since") or now)) // 60)
    if age < 1:
        return line
    if line == run.stage and quiet.get("who"):
        line = f"⏳ {quiet['who']}"
    verdict = quiet.get("verdict")
    mark = "💀 " if verdict == "dead" else "🚨 " if verdict != "healthy" and age >= FIX_MINUTES else ""
    return f"{mark}{line} {age}m"


def partial_of(run: RunState | None) -> dict[str, Any] | None:
    """Return the contract's partial object (live-check outcome) or None when the run has none."""
    found = run.extra.get("partial") if run is not None else None
    if run is None or not isinstance(found, dict):
        return None
    keys = ("done", "open", "deferred")
    return {key: list(found.get(key, [])) for key in keys} | {"followup_id": run.extra.get("followup_id")}


def _assignee(task: TaskLike, run: RunState | None) -> str:
    """Return the human for a manual note or no repo, else the run's assignee (Claude by default)."""
    if kuhys(task.title, getattr(task, "parts", ())):
        return "human"
    if run is not None:
        return run.assignee
    return "human" if is_yours(task) else "claude"


def _updated(run: RunState | None, status: Status, tid: str, ctx: Context) -> float | None:
    """Return when the card last did something: a running card's newest real activity, else its save."""
    if run is None:
        return None
    if column(status) != Column.RUNNING:
        return run.updated
    return max(run.updated, ctx.activity(tid) or 0.0)


def cycle_end(task: TaskLike, run: RunState | None) -> bool:
    """Tell whether a repo card's last cycle ended with parts left: it rests in Backlog with nothing shown."""
    return run is not None and run.stage in CYCLE_ENDS and is_repo_task(task)


def pinned(run: RunState | None) -> str | None:
    """Return the model kuhy pinned the run to, None when there is none."""
    pin = run.extra.get(modelpick.PIN) if run is not None else None
    return pin if isinstance(pin, str) and pin else None


def build_card(task: TaskLike, run: RunState | None, ctx: Context) -> dict[str, Any]:
    """Return the task_card object for one note."""
    tid = task.id
    pin = ctx.pin(tid) or ctx.usual.model or ticketmodel.for_card(task)  # app tickets run on Sonnet (T2582)
    if cycle_end(task, run):  # parts are left: the next cycle; its pin is the one Start runs on
        pin, run = pinned(run) or pin, None
    live = tid in ctx.live
    limit_until = ctx.limit.until if ctx.limit.active else None
    status = compute(task, run, live, limit_until if ctx.limit.holds else None)
    resumes_at = None
    if status == Status.PAUSED_LIMIT:
        resumes_at = run.resume_at if run is not None and run.resume_at else limit_until
    repo_missing = ctx.repo_missing(task.repo) if task.repo else None
    buttons = actions(
        task,
        run,
        status,
        ctx.limit,
        repo_missing=repo_missing,
        now=ctx.now,
        pin=pin,
        effort=ctx.effort(tid),
        usual=ctx.usual,
    )
    card = {
        "id": tid,
        "title": shown_title(task.title),
        "repo": task.repo,
        "priority": task.priority,
        "lane": lane.of_card(task),  # who asked: kuhy first in Backlog (T2580)
        "assignee": _assignee(task, run),
        "stage": run.stage if run is not None else None,
        "status": status.value,
        "column": column(status).value,
        "current": current_line(
            status, run, resumes_at, ctx.now, exhausted=ctx.limit.credits.state == "exhausted"
        ),
        "needs": needs(run).to_dict() if status == Status.NEEDS_YOU and run is not None else None,
        "partial": partial_of(run),
        "cost_usd": cyclefloor.spent(run) if run is not None else 0.0,  # this cycle's (T2480)
        "route": run.extra.get("route") if run is not None else None,
        "tier": tier_badges(task, run),
        "resumes_at": resumes_at,
        "updated": _updated(run, status, tid, ctx),
        "started": cyclefloor.started(run),  # Running stands in this order
        "actions": [a.to_dict() for a in buttons],
        "auto": TOKENOPT if run is not None and is_tokenopt_run(run) else None,
    }
    if (step := step_of(status, run, card["current"], ctx)) is not None:
        card["step"] = step
    if status == Status.YOURS and kuhys(task.title, getattr(task, "parts", ())):
        card["current"] = manual_ask(task)  # what kuhy must do, never "no repo" on a card that has one
    if (label := getattr(task, "triage", None)) is not None:
        card["triage"] = label  # an icon on the card (DOCS-triage.md)
    if task.repo is None and (many := repos_of(task.body)):  # one task over several repos (90e6bbdc-0)
        card["repos"] = list(many)
    if is_suggested(task):
        card["suggested"] = True
    if not getattr(task, "parts", ()):
        card |= your_steps(task.title, task.body)
    card.update(imagelinks.card_fields(task.title, task.body))  # T2535: the note's images, not their markdown
    if errors := len(signatures(task.body)):  # tickets of the errors loop on this card (a badge)
        card["app_error"] = errors
    if (umbrella := card_view(task, run)) is not None:
        card["umbrella"] = umbrella
    if (parts := parts_of(task, run, working=status == Status.WORKING)) is not None:
        card["parts"] = imagelinks.part_titles(with_edit(parts, status, told(run)))  # editable parts (856c0f0a)
    if ctx.short is not None:
        name = shorts.of_card(task, card["title"], card.get("parts"), ctx.short)
        if name != card["title"]:
            card["short"] = name
    if tid in ctx.creating:
        being_created(card)
    return card
