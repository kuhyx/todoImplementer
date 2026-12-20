"""Read a credit session's messages, during his turns and between them (`creditrepl.py`).

kuhy, 2026-12-20 (d4ce7675-0 after a reboot): "then it should continue automatically using regular usage limit".
The SDK's CLI runs queued input by itself: a resumed session first answered a stale task notification ("No
response requested"), then ran the board's reboot note as a second turn. `receive_response` stops at the first
ResultMessage, so the REPL showed an idle prompt while that second turn worked, and its "API Error: 400 You have
reached your specified API usage limits" lay unread until his next message. Now the REPL also reads while it
waits for him, so such a turn shows in the pane and a refusal hands the session to `claude` on the plan at once.
"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from todoimpl.credits import live, pacing

from .creditio import Meter

if TYPE_CHECKING:
    from .creditrepl import Repl

PLAN, CAP = "plan", "cap"  # how a turn ends when the session leaves the credits
REFUSED = "free API credits refused the turn"


async def consume(repl: Repl, meter: Meter, prompt: str | None) -> str | None:
    """Show one turn's messages through its ResultMessage; PLAN (refused), CAP (stopped at the cap) or None."""
    capped = False
    async for msg in repl.client.receive_response():
        repl.running = True
        kind = type(msg).__name__
        if kind == "AssistantMessage":
            repl.show(msg.content)
            live.mark(repl.root, repl.card, meter.add(msg.message_id, msg.model, msg.usage))
            if not capped and pacing.pace(repl.root, time.time()).hard_stop:
                capped = True
                repl.write("\n[free API credits at this week's cap: stopping the turn]\n")
                await repl.client.interrupt()
        elif kind == "UserMessage" and isinstance(msg.content, list):
            repl.show(msg.content)
        elif kind == "ResultMessage":
            repl.session = msg.session_id or repl.session
            repl.record(msg, meter)
            if msg.is_error and repl.failed(str(msg.result or msg.errors or "")):
                repl.hand_to_plan(REFUSED, prompt if prompt is not None else CONTINUE_NOTE)
                return PLAN
    return CAP if capped else None


CONTINUE_NOTE = "The free API credits refused your last turn: you now run on the Max plan. Carry on."


async def idle(repl: Repl) -> str | None:
    """Read a turn the CLI runs by itself while he types nothing (queued input); its end as `consume`."""
    meter = Meter(repl.model)
    try:
        return await consume(repl, meter, None)
    finally:
        repl.running = False
        live.unmark(repl.root, repl.card)


async def next_input(repl: Repl) -> tuple[str | None, str | None]:
    """Wait for his next message while reading what the CLI does meanwhile: (message, end of an idle turn).

    A turn the CLI started by itself is read to its end before his message goes in, so his turn's replies are
    never taken for the queued one's. A refusal or the cap there ends the wait: (None, PLAN or CAP).
    """
    get = asyncio.ensure_future(repl.queue.get())
    while True:
        reader = asyncio.ensure_future(idle(repl))
        done, _ = await asyncio.wait({get, reader}, return_when=asyncio.FIRST_COMPLETED)
        if reader in done:
            end = reader.result()
            if end is not None:
                get.cancel()
                return None, end
            continue  # a queued turn ended on the credits: keep waiting for him
        if not repl.running:  # nothing came from the CLI: stop reading and run his message
            reader.cancel()
            with _quiet():
                await reader
            return get.result(), None
        end = await reader  # the CLI is mid-turn: let it finish first
        if end is not None:  # it left the credits: his message goes to `claude` on the plan
            repl.hand_to_plan(REFUSED if end == PLAN else "free API credits at this week's cap", get.result())
            return None, PLAN
        return get.result(), None


class _quiet:
    """Swallow the CancelledError of a reader we cancelled ourselves."""

    def __enter__(self) -> None:  # noqa: D105
        return None

    def __exit__(self, kind: object, *_: object) -> bool:  # noqa: D105
        return kind is asyncio.CancelledError
