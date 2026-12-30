"""Assembles GET /api/board and GET /api/task/<item-id> from notes, run states and the live/limit context."""

from __future__ import annotations

import os
import shlex
from pathlib import Path
from typing import TYPE_CHECKING, Any

from todoimpl.asks.view import items as ask_items
from todoimpl.peer.book import thread_of
from todoimpl.runner.parsing import parse_questions
from todoimpl.sessions import chain
from todoimpl.sessions.api import projects_dir

from . import cyclefloor, offered, outrank
from .askfallback import fallback
from .card import Context, build_card, cycle_end
from .partedit import with_bodies
from .status import TERM
from .umbrella import detail

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from .state import RunState
    from .types import TaskLike

COLUMNS = (
    ("backlog", "Backlog"),
    ("running", "Running"),
    ("needs_you", "Needs you"),
    ("done", "Done"),
)


def repo_checker() -> Callable[[str | None], str | None]:
    """Return a function mapping a note's repo to its display path when an absolute repo is not a git repo.

    A relative repo (`owner/name`) is never missing: Start finds its checkout by origin or clones it (T2079).
    """

    def missing(repo: str | None) -> str | None:
        path = Path(repo).expanduser() if repo else None
        if path is None or not path.is_absolute() or (path / ".git").exists():
            return None
        home = str(Path.home())
        text = str(path)
        return "~" + text[len(home) :] if text.startswith(home + os.sep) else text

    return missing


def _ask_order(card: dict[str, Any]) -> tuple[int, int, float]:
    """Needs-you cards: questions first (however many), then least effort, then the longest waiting."""
    ask = card["needs"]
    if ask is None:
        return (0, 0, 0.0)
    return (ask["category"] != "questions", ask["effort"], card["updated"] or 0.0)


def build_board(
    tasks: Sequence[TaskLike], runs: dict[str, RunState], ctx: Context, build: str, known: Sequence[str] = ()
) -> dict[str, Any]:
    """Return the /api/board object: every note as a card, grouped by the four fixed columns.

    `repos` is `known` (GitHub's live repos, also one with no note yet, T2413) plus the cards' repos that still
    exist: the filter and the new-task picker never offer a deleted one (`offered.py`).
    """
    built = [(build_card(task, runs.get(task.id), ctx), task.created_by == "claude") for task in tasks]
    order = [key for key, _ in COLUMNS]
    # Inside a column kuhy's own notes come first, then the Needs-you order.
    built.sort(key=lambda pair: (order.index(pair[0]["column"]), pair[1], *_ask_order(pair[0])))
    cards = [card for card, _ in built]
    waiting = outrank.backlog(tasks, dict(runs), ctx.short)
    for card in cards:  # Start asks first while a higher card waits in Backlog (T2583)
        outrank.mark(card, waiting)
    return {
        "build": build,
        "generated_at": ctx.now,
        "slots": {"used": len(ctx.live)},
        "limit": ctx.limit.to_dict(),
        "columns": [
            {"id": key, "label": label, "count": sum(1 for card in cards if card["column"] == key)}
            for key, label in COLUMNS
        ],
        "repos": offered.offered((task.repo for task in tasks), known),
        "tasks": cards,
    }


def _read(path: Path) -> str | None:
    """Return the file text, None when it does not exist."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def resume_command(run: RunState | None) -> str | None:
    """Return `cd <worktree> && claude --resume <id>`, None without a session and a worktree."""
    if run is None or not run.session_id or not run.worktree:
        return None
    return f"cd {shlex.quote(run.worktree)} && claude --resume {shlex.quote(run.session_id)}"


def session_of(run: RunState | None) -> str | None:
    """Return the card's Claude Code session id: the headless one, else its terminal session's (`term`).

    A terminal card keeps no `session_id` of its own: term/watch.py records its tmux session under `term`, so
    without this its drawer showed only the note's text and never the session's work (kuhy, 2026-12-15).
    """
    if run is None:
        return None
    if run.session_id:
        return run.session_id
    view = run.extra.get(TERM)
    sid = view.get("session_id") if isinstance(view, dict) else None
    return sid if isinstance(sid, str) and sid else None


def previous_of(session_id: str | None) -> str | None:
    """Return the session the card's session continues after a handoff (the context gate), else None."""
    return chain.previous(session_id, projects_dir()) if session_id else None


def _stages(run: RunState | None) -> list[dict[str, Any]]:
    """Return the stage history of the current cycle; a run that recorded none gets its current stage."""
    if run is None:
        return []
    if run.stages:
        since = cyclefloor.since(run)
        return [s for s in run.stages if float(s.get("started") or 0) >= since]
    return [{"stage": run.stage, "started": run.started_at or run.updated, "ended": None}]


def _asks(card: dict[str, Any], run: RunState | None) -> list[dict[str, Any]]:
    """Return the cards of an open Claude question, so it reaches the spec questions' answer view (T1816).

    A question no parser rule splits is one card of its full text (T2525).
    """
    needs = card.get("needs")
    if run is None or needs is None or needs["kind"] != "claude_question":
        return []
    reply = str(run.extra.get("last_reply", ""))
    return [vars(q) for q in parse_questions(reply)] or [card for card in [fallback(reply)] if card]


def build_task(
    task: TaskLike, run: RunState | None, directory: Path, ctx: Context, diff: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Return the /api/task/<item-id> object: card, plan, questions, live check, checks, diff, session.

    A repo card between cycles shows nothing of the shipped one: no plan, stages, diff or peer rows (T2479).
    """
    card = build_card(task, run, ctx)
    with_bodies(card, task)  # the parts' own text, for the editor (856c0f0a)
    umbrella = detail(task, run)
    since = cyclefloor.since(run)
    if rests := cycle_end(task, run):
        run, diff, since = None, None, float("inf")
    return {
        "card": card,
        "body": task.body or (run.note_body if run is not None and run.note_body is not None else ""),
        "done_check": task.done_check,
        "plan_md": None if rests else _read(directory / "plan.md"),
        "questions": [vars(q).copy() for q in run.spec_questions] if run is not None else [],
        "asks": _asks(card, run),
        "ask_items": ask_items(task.body, run, directory, getattr(task, "parts", ())),
        "checks": run.checks if run is not None else None,
        "live_check": run.live_check if run is not None else None,
        "self_check": run.self_check if run is not None else [],
        "diff": diff,
        "stages": _stages(run),
        "skills_loaded": run.skills_loaded if run is not None else [],
        "worktree": run.worktree if run is not None else None,
        "branch": run.branch if run is not None else None,
        "resume_command": resume_command(run),
        # the card's Claude Code session: its drawer shows that session's transcript, as a session card's does
        "session_id": session_of(run),
        "previous_session_id": previous_of(session_of(run)),
        "effort": next((str(a["value"]) for a in card["actions"] if a["id"] == "effort" and "value" in a), None),
        "lesson": run.lesson if run is not None else None,
        "error": run.error if run is not None else None,
        **({"umbrella": umbrella} if umbrella is not None else {}),
        **({"peer": peer} if (peer := thread_of(directory, since)) else {}),
    }
