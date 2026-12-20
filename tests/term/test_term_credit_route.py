"""A card's terminal session runs on the free API credits while they have room (kuhy, 2026-12-20).

"todo implementer sessions are not using free promotional credits I have available, please make them use it
especially if I am being held at allowance"; "I basically want both of those worlds": the tmux session stays,
and on the credits it is the Agent SDK REPL (`term/creditrepl.py`), which hands itself to `claude` on the plan.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from todoimpl.apikey import cache
from todoimpl.apikey.keystatus import KeyStatus
from todoimpl.board.state import RunState
from todoimpl.credits import ledger, live, pacing, route
from todoimpl.term import creditio, creditrepl, driver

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


def _settings(**values: object) -> None:
    Path(os.environ["TODOIMPL_SETTINGS"]).write_text(json.dumps(values), encoding="utf-8")


def test_a_session_starts_on_the_credits_while_they_have_room(ready: Path) -> None:
    st = RunState(task_id="c1", stage="term", started_at=0.0)
    line = driver.session_line(st, ready / "c1", prompt_file=ready / "c1" / "term-prompt.md")
    assert st.extra["route"] == "credits"
    assert creditrepl.MODULE in line and "--prompt-file" in line and "--card c1" in line
    assert KEY not in line and "ANTHROPIC_API_KEY" not in line  # the REPL reads the key file itself


def test_a_session_starts_on_the_plan_when_the_credits_are_off_or_capped(ready: Path) -> None:
    st = RunState(task_id="c1", stage="term", started_at=0.0)
    _settings(credits_fallback=False)
    assert driver.session_line(st, ready / "c1", resume="sid", text="hi").startswith("claude --resume sid")
    assert st.extra["route"] == "plan"
    _settings(credits_monthly_usd=4)  # week 1 cap $1, already spent
    ledger.record(ready, task="c1", stem="s1", role="term", route="credits", session_id=None, cumulative=None,
                  ended_at=__import__("time").time(), estimate=5.0)  # fmt: skip
    assert driver.session_line(st, ready / "c1").startswith("claude")
    assert st.extra["route"] == "plan"


def test_keys_fold_a_paste_into_one_message_and_see_escape_alone() -> None:
    keys = creditio.Keys()
    assert keys.feed("ab\x7f\r") == [("text", "ab"), ("back", ""), ("enter", "")]
    assert keys.feed("\x1b[200~line one\nline") == []
    assert keys.feed(" two\x1b[201~\r") == [("paste", "line one\nline two"), ("enter", "")]
    assert keys.feed("\x1b[A") == []  # an arrow key is no Escape
    assert keys.feed("\x1b") == [("esc", "")]


def test_a_marked_session_counts_in_the_pace_until_its_process_ends(ready: Path) -> None:
    creditrepl_pid = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])  # noqa: S603
    try:
        live.mark(ready, "c1", 3.0, pid=creditrepl_pid.pid)
        assert live.costs(ready) == [3.0]
        assert pacing.pace(ready, 1e9).running == 1
    finally:
        creditrepl_pid.kill()
        creditrepl_pid.wait()
    assert live.costs(ready) == []
    live.unmark(ready, "c1")
    assert not (ready / live.DIR / "c1.json").exists()


def test_the_server_sees_a_line_another_process_appended(ready: Path) -> None:
    assert ledger.spent(ready, 0.0) == 0.0
    line = {"stem": "x", "task": "c1", "role": "term", "route": "credits", "session_id": "s",
            "cumulative_usd": None, "delta_usd": 1.5, "ended_at": 10.0}  # fmt: skip
    with (ready / ledger.LEDGER_FILE).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line) + "\n")
    assert ledger.spent(ready, 0.0) == 1.5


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


@dataclass
class Client:
    replies: list[Any]
    asked: list[str] = field(default_factory=list)
    interrupted: int = 0

    async def query(self, prompt: str) -> None:
        self.asked.append(prompt)

    async def receive_response(self) -> Any:  # noqa: ANN401
        for msg in self.replies:
            yield msg

    async def interrupt(self) -> None:
        self.interrupted += 1


def _repl(root: Path, client: Client) -> tuple[creditrepl.Repl, list[str]]:
    shown: list[str] = []
    ns = argparse.Namespace(root=str(root), card="c1", run_dir=str(root / "c1"), pin=None, resume=None,
                            text=None, prompt_file=None)  # fmt: skip
    repl = creditrepl.Repl(ns, shown.append)
    repl.client = client
    return repl, shown


def test_a_turn_is_written_to_the_ledger_on_the_credit_route(ready: Path) -> None:
    client = Client([AssistantMessage([Block("done")], {"output_tokens": 10}), ResultMessage(0.25)])
    repl, shown = _repl(ready, client)
    assert asyncio.run(repl.turn("fix it")) is True
    assert client.asked == ["fix it"]
    assert ledger.spent(ready, 0.0) == pytest.approx(0.25)
    assert repl.session == "sid-1" and repl.handoff is None
    assert any("done" in s for s in shown)
    assert not (ready / live.DIR / "c1.json").exists()


def test_the_cap_mid_turn_stops_it_and_hands_the_session_to_the_plan(ready: Path) -> None:
    _settings(credits_monthly_usd=4)  # week 1 cap = $1
    big = {"output_tokens": 200_000}  # $4 at Opus rates
    client = Client([AssistantMessage([Block("work")], big), ResultMessage(4.0)])
    repl, _ = _repl(ready, client)
    assert asyncio.run(repl.turn("go")) is False
    assert client.interrupted == 1
    assert repl.handoff is not None and repl.handoff[:2] == ["zsh", "-ic"]
    assert "--resume sid-1" in repl.handoff[2] and "Max plan" in repl.handoff[2]


def test_no_room_before_a_turn_sends_the_message_to_claude_on_the_plan(ready: Path) -> None:
    _settings(credits_fallback=False)
    client = Client([])
    repl, _ = _repl(ready, client)
    repl.session = "sid-9"
    assert asyncio.run(repl.turn("next step")) is False
    assert client.asked == []
    assert repl.handoff is not None and "--resume sid-9" in repl.handoff[2] and "next step" in repl.handoff[2]
    assert route.choose(ready, 1e9).route != route.CREDITS


def test_slash_plan_hands_over_without_a_prompt(ready: Path) -> None:
    repl, _ = _repl(ready, Client([]))
    repl.session = "sid-2"
    assert asyncio.run(repl.turn("/plan")) is False
    assert repl.handoff == ["zsh", "-ic", "claude --resume sid-2"]


def test_the_context_gates_handoff_is_continued_on_the_credits(ready: Path) -> None:
    """kuhy (2026-12-20): at the 120k cap the gate opened `claude` on the plan in a tmux window; now the REPL
    tells the gate where to write the handoff (headless) and goes on from it in a new credit session."""
    client = Client([ResultMessage(0.1)])
    repl, _ = _repl(ready, client)
    assert asyncio.run(repl.turn("go")) is True
    run_dir = ready / "c1"
    env = repl.options(type("Sdk", (), {"ClaudeAgentOptions": lambda self=None, **kw: kw})(), "k")["env"]
    assert env["CC_CONTINUE_HANDOFF_DIR"] == str(run_dir / creditrepl.HANDOFF_DIR)
    assert repl.handoff_file() is None
    handoff = run_dir / creditrepl.HANDOFF_DIR / f"auto-{repl.session}.md"
    handoff.parent.mkdir(parents=True)
    handoff.write_text("# Continue", encoding="utf-8")
    assert repl.handoff_file() == handoff
    repl.taken.add(str(handoff))
    assert repl.handoff_file() is None
