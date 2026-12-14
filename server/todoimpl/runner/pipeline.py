"""What a drive of one card needs from the scheduler, and the old stage pipeline's names still in use.

The stage pipeline itself (spec, plan, implement, live_check, checks, shipping, closing as headless turns) is
gone: every card runs as a terminal session (DOCS-term.md, plan Step 3). `WORK_STAGES` names the stages a card
of the old pipeline may still rest at; its next drive moves it to its session (`term/cutover.py`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from .repolock import RepoLocks

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from todoimpl.todo_mcp.model import Task

    from .launch import Handle

WORK_STAGES = ("spec", "plan", "implement", "live_check", "checks", "shipping", "closing")


class Closer(Protocol):
    """The part of the service's ItemView a drive needs: closing a card and adding a follow-up."""

    def close_task(self, card: str, evidence: str) -> None: ...  # noqa: D102
    def add_task(self, repo: str, title: str, body: str = "") -> Task: ...  # noqa: D102


class CancelledError(Exception):
    """kuhy cancelled the run."""


class LimitHitError(Exception):
    """The plan limit is active until `until`."""

    def __init__(self, until: float) -> None:  # noqa: D107
        super().__init__(until)
        self.until = until


@dataclass(frozen=True)
class Ctx:
    """What a drive needs from the scheduler."""

    root: Path
    run_dir: Path
    client: Closer
    publish: Callable[[dict[str, Any]], None]
    register: Callable[[Handle | None], None]
    now: Callable[[], float]
    cancelled: Callable[[], bool]
    check_timeout: float
    inbox: Callable[[], list[str]]
    locks: RepoLocks = field(default_factory=RepoLocks)  # the engine's per-repo lock (umbrella children too)
