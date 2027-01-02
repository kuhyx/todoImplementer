"""The context cap's pieces: the meter, the cap setting, the brake, the marker, the seed."""

from typing import Any

from todoimpl.board.state import RunState
from todoimpl.runner import ctxcap


def event(usage: object, *, parent: object = None, message: object = "default") -> dict[str, Any]:
    body = {"id": "m", "usage": usage} if message == "default" else message
    return {"type": "assistant", "message": body, "parent_tool_use_id": parent}


def run() -> RunState:
    return RunState(task_id="abcd1234-0", stage="implement")


def test_t2365_the_meter_adds_the_three_input_kinds_of_the_main_thread_only() -> None:
    usage = {
        "input_tokens": 3,
        "cache_creation_input_tokens": 40,
        "cache_read_input_tokens": 500,
        "output_tokens": 9,
    }
    assert ctxcap.context_of(event(usage)) == 543  # output is not context
    assert ctxcap.context_of(event(usage, parent="toolu_1")) is None  # a subagent's message
    assert ctxcap.context_of(event(None)) is None
    assert ctxcap.context_of(event(None, message=None)) is None
    assert ctxcap.context_of(event({"input_tokens": 0})) is None  # a synthetic message
    assert ctxcap.context_of(event({"input_tokens": True, "cache_read_input_tokens": "9"})) is None
