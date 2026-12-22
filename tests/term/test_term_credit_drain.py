"""A credit REPL reads the turns its CLI runs by itself while he types nothing (term/creditdrain.py).

kuhy, 2026-12-20 (d4ce7675-0 after a reboot): a resumed session ran the board's reboot note as a queued second
turn, the API refused it ("usage limits") and the pane sat at an idle prompt until his next message.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from todoimpl.apikey import cache
from todoimpl.apikey.keystatus import KeyStatus
from todoimpl.credits import ledger, live
from todoimpl.term import creditrepl

KEY = "sk-ant-api03-" + "x" * 30


@pytest.fixture
def ready(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Credits usable: a key, an SDK python, a cached ok status. Returns the run root."""
    Path(os.environ["TODOIMPL_APIKEY"]).write_text(KEY, encoding="utf-8")
    monkeypatch.setenv("TODOIMPL_SDK_PYTHON", sys.executable)
    cache.put(KeyStatus("ok", date(2099, 1, 1), "fine"))
    ledger.reset()
    live.reset()
    root = tmp_path / "root"
    (root / "c1").mkdir(parents=True)
    return root


@dataclass
class Block:
    text: str = ""


Block.__name__ = "TextBlock"


@dataclass
class AssistantMessage:
    content: list[Any]
    usage: dict[str, Any]
    message_id: str = "m1"
    model: str = "claude-opus-5-5"


@dataclass
class ResultMessage:
    total_cost_usd: float
    session_id: str = "sid-1"
    is_error: bool = False
    result: str = ""
    errors: Any = None


def _repl(root: Path, client: Any) -> tuple[creditrepl.Repl, list[str]]:  # noqa: ANN401
    shown: list[str] = []
    ns = argparse.Namespace(root=str(root), card="c1", run_dir=str(root / "c1"), pin=None, resume=None,
                            text=None, prompt_file=None)  # fmt: skip
    repl = creditrepl.Repl(ns, shown.append)
    repl.client = client
    return repl, shown

LIMIT = "API Error: 400 You have reached your specified API usage limits. You will regain access on 2027-01-01."


class Feed:
    """A client whose CLI runs turns of its own: each `receive_response` yields the next queued one, then waits."""

    def __init__(self, turns: list[list[Any]]) -> None:  # noqa: D107
        self.turns = turns
        self.asked: list[str] = []

    async def query(self, prompt: str) -> None:  # noqa: D102
        self.asked.append(prompt)

    async def receive_response(self) -> Any:  # noqa: ANN401
        if not self.turns:
            await asyncio.Event().wait()  # nothing queued: block, as the SDK does
        for msg in self.turns.pop(0):
            yield msg

    async def interrupt(self) -> None:  # noqa: D102
        return None


def _run(repl: Any) -> Any:  # noqa: ANN401
    from todoimpl.term import creditdrain  # noqa: PLC0415

    return asyncio.run(asyncio.wait_for(creditdrain.next_input(repl), 5))


def test_a_queued_turn_the_api_refuses_hands_the_session_to_the_plan_without_his_message(ready: Path) -> None:
    feed = Feed([[AssistantMessage([Block(LIMIT)], {}), ResultMessage(0.0, is_error=True, result=LIMIT)]])
    repl, shown = _repl(ready, feed)
    message, end = _run(repl)
    assert (message, end) == (None, "plan")
    assert repl.handoff is not None and "--resume sid-1" in repl.handoff[2] and "Max plan" in repl.handoff[2]
    assert any("refused" in s for s in shown)


def test_a_queued_turn_on_the_credits_is_shown_then_his_message_runs(ready: Path) -> None:
    feed = Feed([[AssistantMessage([Block("carried on")], {"output_tokens": 5}), ResultMessage(0.1)]])
    repl, shown = _repl(ready, feed)

    async def go() -> Any:  # noqa: ANN401
        from todoimpl.term import creditdrain  # noqa: PLC0415

        task = asyncio.ensure_future(creditdrain.next_input(repl))
        await asyncio.sleep(0.05)
        repl.queue.put_nowait("next")
        return await asyncio.wait_for(task, 5)

    assert asyncio.run(go()) == ("next", None)
    assert any("carried on" in s for s in shown) and repl.handoff is None


def test_his_message_goes_straight_in_when_the_cli_is_quiet(ready: Path) -> None:
    repl, _ = _repl(ready, Feed([]))
    repl.queue.put_nowait("hello")
    assert _run(repl) == ("hello", None)


@dataclass
class SystemMessage:
    subtype: str = "hook_response"


class Hang:
    """A client that sends `first` and then nothing more, as the CLI did after the reboot of 2026-12-21."""

    def __init__(self, first: list[Any]) -> None:  # noqa: D107
        self.first = first

    async def receive_response(self) -> Any:  # noqa: ANN401
        for msg in self.first:
            yield msg
        self.first = []
        await asyncio.Event().wait()

    async def interrupt(self) -> None:  # noqa: D102
        return None


def test_a_system_message_between_turns_does_not_hold_his_message(ready: Path) -> None:
    """kuhy, 2026-12-22: 1a0b134a-0 sat a day on 'i want them started now' behind a turn that never came."""
    repl, _ = _repl(ready, Hang([SystemMessage()]))

    async def go() -> Any:  # noqa: ANN401
        from todoimpl.term import creditdrain  # noqa: PLC0415

        task = asyncio.ensure_future(creditdrain.next_input(repl))
        await asyncio.sleep(0.05)
        repl.queue.put_nowait("i want them started now")
        return await asyncio.wait_for(task, 5)

    assert asyncio.run(go()) == ("i want them started now", None)
    assert repl.handoff is None and not repl.running


def test_a_turn_gone_quiet_hands_his_message_to_the_plan(ready: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from todoimpl.term import creditdrain  # noqa: PLC0415

    monkeypatch.setattr(creditdrain, "STALL_S", 0.2)
    repl, shown = _repl(ready, Hang([AssistantMessage([Block("working")], {})]))
    repl.session = "sid-1"

    async def go() -> Any:  # noqa: ANN401
        task = asyncio.ensure_future(creditdrain.next_input(repl))
        await asyncio.sleep(0.05)
        repl.queue.put_nowait("go on")
        return await asyncio.wait_for(task, 5)

    assert asyncio.run(go()) == (None, "plan")
    assert repl.handoff is not None and "--resume sid-1" in repl.handoff[2] and "go on" in repl.handoff[2]
    assert any("went quiet" in s for s in shown) and any("a turn is running" in s for s in shown)


class Slow:
    """A client mid-turn when his message comes: Claude's reply now, the turn's ResultMessage a moment later."""

    def __init__(self) -> None:  # noqa: D107
        self.sent = False

    async def receive_response(self) -> Any:  # noqa: ANN401
        if self.sent:
            await asyncio.Event().wait()
        self.sent = True
        yield AssistantMessage([Block("almost")], {})
        await asyncio.sleep(0.2)
        yield ResultMessage(0.1)

    async def interrupt(self) -> None:  # noqa: D102
        return None


def test_his_message_waits_for_the_running_turn_then_goes_in(ready: Path) -> None:
    repl, shown = _repl(ready, Slow())

    async def go() -> Any:  # noqa: ANN401
        from todoimpl.term import creditdrain  # noqa: PLC0415

        task = asyncio.ensure_future(creditdrain.next_input(repl))
        await asyncio.sleep(0.05)
        repl.queue.put_nowait("next")
        return await asyncio.wait_for(task, 5)

    assert asyncio.run(go()) == ("next", None)
    assert repl.handoff is None and any("a turn is running" in s for s in shown)
