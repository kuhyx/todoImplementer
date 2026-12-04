"""A free turn whose gateway keeps answering 502 ends early and rests on the ladder (stall-model).

Card bcf6a474-0, 2026-11-27: ten `api_retry` lines (0.5 s ... 20 s of back-off) before the first answer kept
the card quiet for 70 s.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from todoimpl.board.state import RunState
from todoimpl.runner import freeroute, gatewaywatch, retry
from todoimpl.runner.stream import Retry, StreamParser

DELAYS_MS = (555, 1219, 2500, 5000, 10000, 20000, 30000, 30000, 30000, 30000)  # claude's own back-off


def _retry(attempt: int) -> str:
    return json.dumps(
        {
            "type": "system", "subtype": "api_retry", "attempt": attempt, "max_retries": 10,
            "retry_delay_ms": DELAYS_MS[attempt - 1], "error_status": 502, "error": "server_error",
        }
    )  # fmt: skip


def _event(kind: str) -> str:
    return json.dumps({"type": "stream_event", "event": {"type": kind}})


def test_the_parser_adds_up_the_back_off_and_says_so_on_the_feed() -> None:
    seen: list[Retry] = []
    parser = StreamParser()
    parser.on_retry = seen.append
    feed = [parser.feed(_retry(n)) for n in (1, 2, 3)]
    assert [info.attempt for info in seen] == [1, 2, 3]
    assert seen[-1].waited == 0.555 + 1.219 + 2.5
    assert seen[-1].status == 502
    assert feed[0][0].text == "API answered 502: retry 1 of 10"


def test_a_ping_is_no_answer_but_a_message_start_is() -> None:
    seen: list[Retry] = []
    parser = StreamParser()
    parser.on_retry = seen.append
    parser.feed(_retry(1))
    parser.feed(_event("ping"))
    parser.feed(_retry(2))
    assert seen[-1].waited == 0.555 + 1.219
    parser.feed(_event("message_start"))
    parser.feed(_retry(3))  # a new request's first retry: the count starts again
    assert seen[-1].waited == 2.5


def test_the_watch_stops_the_turn_once_the_back_off_adds_up_and_only_once() -> None:
    stops: list[int] = []
    said: list[tuple[str, str]] = []
    parser = StreamParser()
    gatewaywatch.arm(parser, lambda: stops.append(1), lambda kind, text: said.append((kind, text)))
    for n in range(1, 5):
        parser.feed(_retry(n))
    assert not stops  # 9.3 s of back-off: still under the limit
    for n in range(5, 8):
        parser.feed(_retry(n))
    assert stops == [1]
    assert parser.result.is_error
    assert parser.result.text.startswith(retry.GATEWAY_OUT)
    assert said == [("error", parser.result.text)]
    assert "502" in parser.result.text


def test_a_turn_the_watch_stopped_rests_on_the_ladder_as_a_gateway_wait() -> None:
    st = RunState(task_id="bcf6a474-0", stage="spec", extra={})
    parser = StreamParser()
    gatewaywatch.arm(parser, lambda: None, lambda *_: None)
    for n in range(1, 6):
        parser.feed(_retry(n))
    wait = retry.failure(st, now=0.0, stage="spec", reason=parser.result.text, tail="", killed=True)
    assert isinstance(wait, retry.RetryLaterError)
    assert wait.kind == "gateway"
    assert st.extra.get("kill_retries") is None  # a gateway outage spends no crash or kill budget


def test_a_free_turn_runs_with_claudes_own_retry_cap_lowered(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(freeroute, "free_bin", lambda: ["claude-free"])
    inv = freeroute.build("implement", "do it", tmp_path / "wt")
    assert inv.env["CLAUDE_CODE_MAX_RETRIES"] == str(freeroute.RETRIES)
    assert freeroute.RETRIES < 10
