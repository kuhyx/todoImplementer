"""The two clicks that end a card by hand; `ServiceBackend` binds them from here as its methods.

Won't do (T2045): a card no turn works on is dropped; its resting run is cancelled, its notes abandoned.
Done manually (T2064): kuhy did the work; every note is closed as done, the run is stopped and rests in Done.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.board import autorun
from todoimpl.board.actions import FINAL_STAGES
from todoimpl.board.state import load, run_dir
from todoimpl.board.status import REOPENED
from todoimpl.runner.scheduler import RunnerError
from todoimpl.runner.stopping import refusal
from todoimpl.todo_mcp.model import TodoError

from . import donetitle
from .view import ItemView

if TYPE_CHECKING:
    from .backend import ServiceBackend


def wont(backend: ServiceBackend, id8: str) -> None:
    """Abandon the notes first (it refuses before any write), then cancel a run that has not ended."""

    def drop() -> None:
        view = getattr(backend.scheduler, "client", None)  # the real Scheduler reads notes via an ItemView
        if not isinstance(view, ItemView):
            msg = "this board has no todo view to abandon notes through"
            raise TodoError(msg)
        view.wont(id8)
        run = load(run_dir(backend.root, id8))
        if run is not None and run.stage not in FINAL_STAGES:
            backend.scheduler.cancel(id8)

    backend._click(id8, "wont", drop)  # noqa: SLF001 - the shared click path: errors, poke, intervention log


EVIDENCE = "done manually: kuhy finished it himself"


def done_manually(backend: ServiceBackend, id8: str) -> None:
    """Close the notes first (it refuses before any write), then stop the run and rest it."""

    def finish() -> None:
        view = getattr(backend.scheduler, "client", None)
        if not isinstance(view, ItemView):
            msg = "this board has no todo view to close notes through"
            raise TodoError(msg)
        run = load(run_dir(backend.root, id8))
        shown = next((t for t in backend.cache.snapshot().tasks if t.id == id8), None)
        if run is not None and (why := refusal(run.stage, repotask=bool(shown and shown.parts))) is not None:
            raise RunnerError(why, "disabled")
        again = run is not None and run.extra.get(REOPENED) and shown is not None and shown.status == "done"
        # a card a message opened again: its notes are closed already
        found = shown if again else view.done_manually(id8, EVIDENCE)
        backend.scheduler.done_manually(
            id8,
            repo=found.repo,
            title=found.item.title,
            repotask=bool(found.parts),
            tasks=donetitle.of_parts(found),
        )

    backend._click(id8, "done_manually", finish)  # noqa: SLF001 - the shared click path


OVERSEER = "closed by the overseer: every ticket on the automatic note is closed"


def close_empty(backend: ServiceBackend, id8: str) -> bool:
    """Close the automatic note once no box is open (`term/autopilot.py`); False when a fresh read finds one.

    The cache may be older than a ticket the errors loop just filed: the note is read fresh first, and only
    its section is closed, so no open box is ever ticked or marked shipped here (Done manually would).
    """
    view = getattr(backend.scheduler, "client", None)
    if not isinstance(view, ItemView):
        return False
    fresh = view.get_task(id8)
    if autorun.open_boxes(fresh.body):
        backend.cache.poke()
        return False
    view.close_task(id8, OVERSEER)
    backend.scheduler.done_manually(id8, repo=fresh.repo, title=fresh.title, repotask=False)
    return True
