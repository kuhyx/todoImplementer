"""What the service needs from todoimpl.runner.scheduler.Scheduler (brief interface)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence


class SchedulerLike(Protocol):
    """Scheduler(client, root) as the brief specifies it."""

    def start(self, id8: str, *, auto_ship: bool | None = None, extra: dict[str, Any] | None = None) -> None:  # noqa: D102
        ...

    def spec_answers(self, id8: str, answers: dict[str, str]) -> None:  # noqa: D102
        ...

    def spec_ok(self, id8: str) -> None:  # noqa: D102
        ...

    def send(self, id8: str, text: str) -> None:  # noqa: D102
        ...

    def send_now(self, card: str, title: str = "") -> bool | None:  # noqa: D102
        ...

    def ship(self, id8: str) -> None:  # noqa: D102
        ...

    def cancel(self, id8: str) -> None:  # noqa: D102
        ...

    def done_manually(  # noqa: D102, PLR0913
        self,
        id8: str,
        *,
        repo: str | None = None,
        title: str = "",
        repotask: bool = False,
        tasks: Sequence[str] = (),
    ) -> None: ...

    def mark(self, id8: str, key: str, value: dict[str, Any] | None) -> None:  # noqa: D102
        ...

    def set_model(self, id8: str, model: str, note: str = "") -> None:  # noqa: D102
        ...

    def set_effort(self, id8: str, level: str) -> None:  # noqa: D102
        ...

    def answer_prompt(self, card: str, ask: str, *, allow: bool) -> None:  # noqa: D102
        ...

    def running(self) -> set[str]:  # noqa: D102
        ...

    def subscribe(self, id8: str, after: int = 0) -> Iterator[dict[str, Any]]:  # noqa: D102
        ...
