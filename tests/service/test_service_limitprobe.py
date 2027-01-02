"""build_backend starts the limit probe."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from servicefakes import FakeScheduler
from todoimpl.runner import limitprobe
from todoimpl.service import build_backend
from todoimpl.todo_mcp.client import TodoClient
from todoimpl.usage import oauth

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from fake_todo_mcp import FakeTodoMcp


def test_build_backend_starts_the_probe_loop(
    fake: FakeTodoMcp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = threading.Event()

    def fetch(now: float) -> oauth.Probe:
        seen.set()
        return oauth.Probe(now, None, None)

    made: list[limitprobe.LimitProbe] = []
    start = limitprobe.LimitProbe.start
    monkeypatch.setattr(oauth, "fetch", fetch)
    monkeypatch.setattr(limitprobe.LimitProbe, "start", lambda self: (made.append(self), start(self)))
    backend = build_backend(
        root=tmp_path, build="x", client=TodoClient(fake.url, fake.token), scheduler=FakeScheduler()
    )
    try:
        assert seen.wait(5)
    finally:
        made[0].stop()
        backend.cache.stop()
