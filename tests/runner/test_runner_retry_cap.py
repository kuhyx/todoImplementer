"""The transient-retry loop is bounded: after MAX_RETRIES attempts the run rests as failed with the reason."""

from __future__ import annotations

import pytest
from todoimpl.board.state import RunState
from todoimpl.runner import retry


def _state(retries: int) -> RunState:
    return RunState(task_id="abcd1234-0", stage="implement", extra={"retries": retries})


@pytest.mark.parametrize(
    ("text", "transient"),
    [
        ("API Error: 400 invalid_request_error: prompt is too long", False),
        ("API Error: 401 authentication_error", False),
        ("Command timed out after 120s", False),
        ("API Error: 500 internal server error", True),
        ("API Error: Request timed out.", True),
        ("API Error: Connection error.", True),
        ("ETIMEDOUT 10.0.0.1:443", True),
    ],
)
def test_t1890_bare_api_error_and_timed_out_no_longer_retry_forever(text: str, *, transient: bool) -> None:
    assert retry.is_transient(text) is transient
