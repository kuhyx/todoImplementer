"""No test leaves a server loop running that would act on a later test in the same process."""

import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from todoimpl.apikey.monitor import KeyMonitor
from todoimpl.runner import leftbehind
from todoimpl.runner.holdceiling import Ceiling

LOOPS: list[KeyMonitor | Ceiling] = []  # every such loop a test started; stopped when the test ends (T2434)


@pytest.fixture(autouse=True)
def _no_leaked_loop(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Stop each key monitor and hold ceiling loop a test started (T2434): a full `build_backend` starts both.

    A key monitor left running rewrites the process-wide key cache whenever a later test writes a key file, so
    that test's credits route reads unusable. A hold ceiling left running files a later test's heavy build a
    second time (21b9c44a-0).
    """

    def track(loop: type[KeyMonitor | Ceiling]) -> None:
        start: Callable[..., None] = loop.start

        def tracked(self: KeyMonitor | Ceiling) -> None:
            LOOPS.append(self)
            start(self)

        monkeypatch.setattr(loop, "start", tracked)

    track(KeyMonitor)
    track(Ceiling)
    yield
    while LOOPS:
        LOOPS.pop().stop()
    names = {"apikey-monitor", "hold-ceiling"}
    if left := sorted(t.name for t in threading.enumerate() if t.name in names and t.is_alive()):
        pytest.fail(f"this test left a loop running: {', '.join(left)}")


@pytest.fixture(autouse=True)
def _no_real_browser_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let the hold ceiling's sweep find no browser of the PC (d2c43923).

    The tests that tick a ceiling once ended a real one. A test that passes its own `/proc` still searches that.
    """
    search = leftbehind.browsers
    monkeypatch.setattr(leftbehind, "browsers", lambda proc=None: search(proc) if isinstance(proc, Path) else [])
