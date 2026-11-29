"""T2629: a free combo member whose login expired is the gateway's fault: the card waits, crash budget kept.

Live (2026-11-29 12:38): OmniRoute reset kilo-gateway's `testStatus`, the gateway put the logged-out provider
back in `free-best`, and three no-limit children each spent a crash retry on its 401 (one more and they were
Needs you). The gateway half (`_gw_combo._logged_out` in ~/src/utils) keeps such a provider out; this half
makes a 401 that still gets through wait on the ladder until the next health tick drops it.
"""

from __future__ import annotations

import pytest
from todoimpl.board.state import RunState
from todoimpl.runner import retry

GONE = (
    "free model error: 401 kilo-gateway/kilo-auto/free: auth — [kilo-gateway] All 1 connection(s) "
    "authentication expired — please reconnect in the dashboard (HTTP 401)"
)


@pytest.mark.parametrize(
    "text",
    [
        GONE,
        "free model error: kilo-gateway/kilo-auto/free: auth — [kilo-gateway] connections expired (HTTP 401)",
        "free model error: [401]: Your authentication token is invalid. Please sign in again.",
    ],
)
def test_t2629_a_logged_out_free_provider_reads_as_transient(text: str) -> None:
    assert retry.is_transient(text)


def test_t2629_a_401_outside_the_free_models_is_not_waited_out() -> None:
    assert not retry.is_transient("API Error: 401 invalid x-api-key")


def test_t2629_a_logged_out_free_provider_never_spends_the_crash_budget() -> None:
    st = RunState(task_id="aaaa1111-0", stage="implement")
    st.extra["crash_retries"] = retry.MAX_CRASH_RETRIES - 1
    got = retry.failure(st, now=0.0, stage="implement", reason=GONE, tail="")
    assert isinstance(got, retry.RetryLaterError)
    assert st.extra["crash_retries"] == retry.MAX_CRASH_RETRIES - 1
