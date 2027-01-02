"""The limit probe stores what the plan says about its real usage."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from todoimpl.runner.limitprobe import LimitProbe
from todoimpl.usage import oauth

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

NOW = 1_794_320_000.0
FRIDAY = NOW + 2.75 * 86400


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> float:
        return self.now


def _usable(now: float) -> oauth.Probe:
    return oauth.Probe(now, None, oauth.Window(0.03, FRIDAY))


def _make(root: Path, fetch: Callable[[float], oauth.Probe | None], clock: Clock, **kw: float) -> LimitProbe:
    return LimitProbe(root, fetch=fetch, clock=clock, **kw)


def test_an_unknown_probe_changes_nothing(tmp_path: Path) -> None:
    assert _make(tmp_path, lambda _now: None, Clock()).tick() is None
    assert oauth.load(tmp_path) is None


def test_a_probe_is_stored(tmp_path: Path) -> None:
    assert _make(tmp_path, _usable, Clock()).tick() is not None
    assert oauth.load(tmp_path) is not None


def test_the_loop_probes_at_start_and_stops(tmp_path: Path) -> None:
    seen = threading.Event()

    def fetch(now: float) -> oauth.Probe:
        seen.set()
        return _usable(now)

    probe = _make(tmp_path, fetch, Clock(), interval=0.05)
    probe.start()
    probe.start()  # idempotent
    assert seen.wait(5)
    probe.stop()
    probe.stop()
    assert oauth.load(tmp_path) == _usable(NOW)


def test_a_crashing_fetch_never_kills_the_loop(tmp_path: Path) -> None:
    hits = threading.Event()
    n = [0]

    def fetch(now: float) -> oauth.Probe:
        n[0] += 1
        if n[0] == 1:
            raise RuntimeError("boom")
        hits.set()
        return _usable(now)

    probe = _make(tmp_path, fetch, Clock(), interval=0.05)
    probe.start()
    assert hits.wait(5)
    probe.stop()


def test_stop_before_the_start_is_a_noop(tmp_path: Path) -> None:
    probe = _make(tmp_path, _usable, Clock())
    probe.stop()
