"""End a free turn whose gateway keeps failing, instead of waiting out claude's ten back-offs (stall-model).

Card bcf6a474-0 (2026-11-27): the free models' gateway answered 502 to the same request ten times in a
row, and claude backed off 0.5 s, 1.2 s ... up to 20 s between them, so the card showed nothing for
60-400 s (21 of the 67 `stall-model` rows, every one after the last stall fix). claude's own cap is
lowered on the route (`freeroute.RETRIES`); this watch ends the turn as soon as the announced back-offs
add up to `AFTER` s whatever the harness does with the env. The turn ends as an API error that is not
the task's fault, so the card rests on the retry ladder (`retry.failure`, kind `gateway`) and the next
turn takes the route chain again: the plan when it can, else the free models once the gateway answers.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .retry import GATEWAY_OUT

if TYPE_CHECKING:
    from collections.abc import Callable

    from .stream import Retry, StreamParser

AFTER = 15.0  # s of announced back-off after which the turn is given up


def text(info: Retry) -> str:
    """Return the turn's error text: the gateway's status, the retries so far and the seconds they took."""
    return f"{GATEWAY_OUT}: {info.status} on {info.attempt} retries, {info.waited:.0f} s of back-off"


def arm(parser: StreamParser, stop: Callable[[], None], say: Callable[[str, str], None]) -> None:
    """Stop the turn once the API retries seen by `parser` have waited `AFTER` s in all."""
    stopped = False

    def on_retry(info: Retry) -> None:
        nonlocal stopped
        if stopped or info.waited < AFTER:
            return
        stopped = True
        parser.result.is_error = True
        parser.result.text = text(info)
        say("error", parser.result.text)
        stop()

    parser.on_retry = on_retry
