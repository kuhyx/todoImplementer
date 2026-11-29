"""T2628: a free model's provider resting its key is waited out, not counted as a crash.

Live (2026-11-29): four no-limit children failed after three crash retries on "free model error: All
credentials for model nvidia/nemotron-3-ultra-550b-a55b are cooling down (reset after 3s)", a wait of seconds.
"""

from __future__ import annotations

import pytest
from todoimpl.board.state import RunState
from todoimpl.runner import retry
from todoimpl.runner.files import NeedsYouError

COOLING = "free model error: All credentials for model nvidia/x are cooling down (reset after 3s)"


@pytest.mark.parametrize(
    "text",
    [
        COOLING,
        "free model error: 429 groq/openai/gpt-oss-120b: Too Many Requests",
        "free model error: rate limited",
        "free model error: Service temporarily unavailable: all targets were skipped (reset after 10s)",
    ],
)
def test_t2628_a_busy_free_provider_reads_as_transient(text: str) -> None:
    assert retry.is_transient(text)


@pytest.mark.parametrize(
    "text",
    [
        "free model error: 400 nvidia/x: model - Input exceeds context window, limit 32768",
        "You've hit your rate limit",  # Claude's own plan limit is not a free provider resting
    ],
)
def test_t2628_other_failures_stay_crashes(text: str) -> None:
    assert not retry.is_transient(text)


def test_t2628_a_cooling_provider_never_spends_the_crash_budget() -> None:
    st = RunState(task_id="aaaa1111-0", stage="implement")
    st.extra["crash_retries"] = retry.MAX_CRASH_RETRIES
    got = retry.failure(st, now=0.0, stage="implement", reason=COOLING, tail="")
    assert isinstance(got, retry.RetryLaterError)
    assert st.extra["crash_retries"] == retry.MAX_CRASH_RETRIES


def test_t2628_a_provider_that_keeps_cooling_still_gives_up() -> None:
    st = RunState(task_id="aaaa1111-0", stage="implement")
    st.extra["retries"] = retry.MAX_API_RETRIES
    assert isinstance(retry.failure(st, now=0.0, stage="implement", reason=COOLING, tail=""), NeedsYouError)
