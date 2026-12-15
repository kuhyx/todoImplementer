"""The autouse fixture that keeps tests off the board's live tmux socket (imported by conftest.py)."""

import os
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from todoimpl.term import host


@pytest.fixture(autouse=True)
def _no_real_tmux(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Give each test its own tmux socket: none starts a real `claude` on the board's live `todoimpl` socket.

    test_t2531_an_error_fix_never_goes_free once left `ti-abcd1234-0` running there for a day (2026-12-15).
    """
    name = f"ti-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(host, "SOCKET", name)
    monkeypatch.setattr(host, "ensure_server", lambda: None)
    yield
    socket = Path(os.environ.get("TMUX_TMPDIR") or "/tmp") / f"tmux-{os.getuid()}" / name  # noqa: S108
    if socket.exists():  # a test that started a session: end its server and the claude in it
        subprocess.run(["tmux", "-L", name, "kill-server"], capture_output=True, timeout=15, check=False)  # noqa: S607
