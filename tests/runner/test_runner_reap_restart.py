"""A Restart right after Cancel waits for the cancelled run's reap before it drives (T2443)."""

from __future__ import annotations

import time

from todoimpl.runner import reap


def test_t2443_settle_returns_at_once_when_no_reap_runs() -> None:
    started = time.monotonic()
    reap.settle("nothing-0")
    assert time.monotonic() - started < 1
