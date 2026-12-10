"""T2670: a resumed free session too long for the 32K window drops its oldest messages; a member rested for minutes waits.

Live (2026-12-04): a0aa663f-2 resumed a pi session of 315 messages. `fit` emptied every old tool result and still
sent 209K characters against a 67K budget; the gateway answered "Input exceeds maximum input tokens ... 37105" on
the first request, so the child failed (a0aa663f-1, -3 the same). a0aa663f-4 spent its three crash retries on
"404 ... Model "mistralai/mistral-large-2512" does not exist. (reset after 2m)": the gateway's fault.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from todoimpl.runner import piturn, retry

FIT = Path(piturn.__file__).with_name("pi") / "fit.ts"
RUN = """
const f = await import(process.argv[1]);
let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const [fn, args] = JSON.parse(raw);
console.log(JSON.stringify(f[fn](...args)));
"""


def _call(fn: str, *args: object) -> Any:
    found = piturn.find_pi()
    node = found[0] if found else shutil.which("node")
    if node is None:
        pytest.skip("no node")
    done = subprocess.run(
        [node, "--input-type=module", "-e", RUN, str(FIT)], input=json.dumps([fn, list(args)]),
        capture_output=True, text=True, timeout=30, check=True,
    )  # fmt: skip
    return json.loads(done.stdout)


def _size(messages: list[dict[str, Any]]) -> int:
    return sum(len(json.dumps(m, separators=(",", ":"))) for m in messages)


def _session(steps: int) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = [{"role": "user", "content": "the task", "timestamp": 0}]
    for i in range(steps):
        call = {"type": "toolCall", "id": f"t{i}", "name": "bash", "arguments": {"command": "x" * 300}}
        messages.append(
            {"role": "assistant", "content": [{"type": "text", "text": "y" * 390}, call], "timestamp": i}
        )
        messages.append(
            {"role": "toolResult", "toolCallId": f"t{i}", "content": [{"type": "text", "text": "z" * 900}]}
        )
        if i % 20 == 19:
            messages.append(
                {"role": "user", "content": [{"type": "text", "text": "resume " * 300}], "timestamp": i}
            )
    return messages


def test_t2670_a_long_resumed_session_is_cut_to_the_budget_by_dropping_its_oldest_messages() -> None:
    room = _call("budget", piturn.WINDOW, piturn.ANSWER, "s" * 5000)
    messages = _session(300)
    out = _call("fit", messages, room)
    assert _size(messages) > 5 * room
    assert _size(out) <= room
    assert out[0] == messages[0]  # the task stays
    assert out[-4:] == messages[-4:]  # the newest messages stay whole
    assert "earlier messages of this session were dropped" in out[1]["content"][0]["text"]
    calls = {
        b["id"] for m in out if m["role"] == "assistant" for b in m["content"] if b["type"] == "toolCall"
    }
    assert all(m["toolCallId"] in calls for m in out if m["role"] == "toolResult")  # no result loses its call
    assert out[2]["role"] != "toolResult"


def test_t2670_a_session_that_fits_by_emptying_results_keeps_every_message() -> None:
    messages = _session(20)
    room = _size(messages) - 1000
    assert len(_call("fit", messages, room)) == len(messages)


def test_t2670_a_gateway_member_rested_for_minutes_waits_like_a_busy_one() -> None:
    gone = (
        "free model error: xkiro/mistralai/mistral-large-2512: model — [xkiro/mistralai/mistral-large-2512] [404]: "
        'Model "mistralai/mistral-large-2512" does not exist. (reset after 2m) (HTTP 404)'
    )
    assert retry.is_transient(gone)
    assert retry.API_SIDE.search(gone)
    assert not retry.is_transient(
        "free model error: 400 nvidia/x: model - Input exceeds context window, limit 32768"
    )
