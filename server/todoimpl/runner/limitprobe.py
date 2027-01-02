"""Asks the plan for its real usage every few minutes: a free read-only call (`usage/oauth.py`).

The weekly hold, the history, the forecast and the run push live on its readings.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from todoimpl import runpush
from todoimpl.sessions import devices
from todoimpl.usage import history, hold, oauth

if TYPE_CHECKING:
    from pathlib import Path

log = logging.getLogger("todoimpl.runner")
INTERVAL = 300.0
NEAR_INTERVAL, NEAR_AT = 60.0, 0.85  # T2533: probe every minute close to the weekly reserve


def _plan_usage(now: float) -> oauth.Probe | None:
    """Ask the plan; looked up at call time so a test can swap oauth.fetch."""
    return oauth.fetch(now)


class LimitProbe:
    """`tick()` probes once and stores what the plan says; `start()` repeats it every `interval` seconds."""

    def __init__(
        self,
        root: Path,
        *,
        fetch: Callable[[float], oauth.Probe | None] | None = None,
        clock: Callable[[], float] = time.time,
        interval: float = INTERVAL,
    ) -> None:
        """Nothing runs until tick() or start()."""
        self.root, self._clock = root, clock
        self._fetch = fetch or _plan_usage
        self._interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def tick(self) -> oauth.Probe | None:
        """Probe once and store the reading."""
        now = self._clock()
        probe = self._fetch(now)
        if probe is None:
            return None
        oauth.save(self.root, probe)
        if (week := probe.seven_day) is not None:  # the weekly reserve (T2533)
            hold.apply_probe(self.root, week.utilization, week.resets_at, now)
            history.record(self.root, week, now)
            history.note_busy(self.root, sum(s == "busy" for s in devices.running().values()), now)
            runpush.observe(week.utilization, week.resets_at, now)  # a push ends at its goal
        return probe

    def start(self) -> None:
        """Run the loop in a daemon thread (idempotent); the first probe happens off the startup path."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="limit-probe", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Stop the loop and wait for it."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(5)

    def wait_after(self, probe: oauth.Probe | None) -> float:
        """Return the wait before the next probe: a minute from 85 % of the weekly window (T2533)."""
        week = probe.seven_day if probe is not None else None
        near = week is not None and week.utilization >= NEAR_AT
        return min(self._interval, NEAR_INTERVAL) if near else self._interval

    def _safe_tick(self) -> oauth.Probe | None:
        try:
            return self.tick()
        except Exception:
            log.exception("limit probe crashed")
            return None

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._stop.wait(self.wait_after(self._safe_tick()))
