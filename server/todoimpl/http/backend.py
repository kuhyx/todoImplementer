"""What the HTTP layer needs from the rest of the system (the Scheduler plus board/usage/lessons)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

ERROR_CODES = (
    "bad_request",
    "forbidden",
    "not_found",
    "disabled",
    "conflict",
    "internal",
    "upstream_unavailable",
)


class BackendError(Exception):
    """A refusal the page should see as-is; code is one of contracts/common.schema.json error codes."""

    def __init__(self, code: str, message: str) -> None:
        """Keep the code and the text the page will show."""
        super().__init__(message)
        self.code = code
        self.message = message


class Backend(Protocol):
    """Reads return contract-shaped dicts; actions return nothing and raise BackendError to refuse."""

    def board(self) -> dict[str, Any]:
        """GET /api/board body."""
        ...

    def task(self, id8: str, *, diff: bool = True) -> dict[str, Any] | None:
        """GET /api/task/<id8> body, None for an unknown task; its diff is null without `diff` (`?diff=0`)."""
        ...

    def shot(self, id8: str, name: str) -> bytes | None:
        """PNG bytes of `<run dir>/shots/<name>` (name already validated), None when absent."""
        ...

    def issues(self, id8: str) -> str | None:
        """Return the task's free-issues.jsonl as written (empty when none), None for an unknown task."""
        ...

    def usage(self) -> dict[str, Any]:
        """GET /api/usage body."""
        ...

    def plan_weeks(self) -> dict[str, Any]:
        """GET /api/tokens/plan-weeks body: every recorded change of the weekly plan limit."""
        ...

    def umbrella(self, id8: str) -> dict[str, Any] | None:
        """GET /api/umbrella/<id8> body (the tracking view), None when the card has no umbrella run."""
        ...

    def worker_log(self, id8: str, child: str) -> str | None:
        """Tail of the child's newest worker log under umbrella `id8`, None when there is none."""
        ...

    def subscribe(self, id8: str) -> Iterator[dict[str, Any]]:
        """Live events (activity|stage|cost|done) of one task's current cycle; blocks between events."""
        ...

    def floor(self, id8: str) -> int:
        """Return the newest activity seq of the earlier cycles (0 when none): no feed shows it (T2479)."""
        ...

    def start(self, id8: str, *, auto_ship: bool | None = None) -> None:
        """Start the next stage chain; `auto_ship` None keeps the run's stored choice."""
        ...

    def spec_answers(self, id8: str, answers: dict[str, str]) -> None:
        """Record answers to spec questions."""
        ...

    def spec_ok(self, id8: str) -> None:
        """Spec OK click."""
        ...

    def send(self, id8: str, text: str, images: Sequence[bytes | str] = ()) -> None:
        """Send text to the task's Claude session; `images` (inline bytes or upload ids) are `[Image #N]`."""
        ...

    def ship(self, id8: str) -> None:
        """Ship click."""
        ...

    def cancel(self, id8: str) -> None:
        """Cancel the run."""
        ...

    def wont(self, id8: str) -> None:
        """Won't do: cancel a resting run, abandon every note behind the card."""
        ...

    def done_manually(self, id8: str) -> None:
        """Done manually: close every note behind the card, stop the run, rest the card in Done."""
        ...

    def done_when(self, id8: str, *, text: str) -> None:
        """Add `Done: <text>` to a card Start refuses for having no done line."""
        ...

    def model(self, id8: str, *, model: str) -> None:
        """Pin the card to a model (an id, or `default` to drop the pin) and run its stage again on it."""
        ...

    def effort(self, id8: str, *, effort: str) -> None:
        """Pin the card's reasoning effort (a level, or `default` to drop the pin); a live session switches."""
        ...

    def set_credits_fallback(self, *, enabled: bool) -> dict[str, Any]:
        """Store the global free-credits fallback setting; return the contract's `credits` object."""
        ...

    def set_run_override(self, *, model: str, effort: str, hours: float | None) -> dict[str, Any]:
        """Store the temporary default model and effort of every card; return the board's `run_override`."""
        ...

    def go(self, id8: str) -> None:
        """Go click on a permission block: run its one-line command, rerun on exit 0."""
        ...

    def allow(self, id8: str, *, ask: str) -> None:
        """Allow click: press Yes at the permission prompt `ask` of the card's session."""
        ...

    def deny(self, id8: str, *, ask: str) -> None:
        """Deny click: press No at it."""
        ...

    def rerun(self, id8: str) -> None:
        """Done, rerun click: kuhy ran the command himself."""
        ...

    def lesson_approve(self, id8: str, lesson_id: str) -> None:
        """Approve a drafted lesson."""
        ...
