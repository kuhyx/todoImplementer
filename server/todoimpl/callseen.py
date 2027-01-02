"""Which functions of the server ever ran, so that the move to Dart ports no dead code (d524e2ca).

Each function costs one callback in the life of the process: `sys.monitoring` switches it off after that.
`<run root>/called.json` maps `file:function` to the day it was first seen. It goes when the move is done.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.runner.files import read_json, write_json

if TYPE_CHECKING:
    from types import CodeType

log = logging.getLogger("todoimpl.callseen")
FILE = "called.json"
EVERY = 300.0
TOOL = 4  # an id that no debugger, coverage tool or profiler takes
HERE = str(Path(__file__).parent) + "/"


class CallSeen:
    """Collects the names; `save()` adds them to those of the earlier runs."""

    def __init__(self, root: Path) -> None:
        """Nothing is watched until start()."""
        self._path = root / FILE
        self._seen: set[str] = set()

    def start(self, every: float = EVERY) -> None:
        """Watch from now on and save from a daemon thread; does nothing when the id is taken."""
        watch = sys.monitoring
        try:
            watch.use_tool_id(TOOL, "callseen")
        except ValueError:
            log.warning("callseen: the monitoring id %s is taken", TOOL)
            return
        watch.register_callback(TOOL, watch.events.PY_START, self._started)
        watch.set_events(TOOL, watch.events.PY_START)
        threading.Thread(target=self._loop, args=(every,), name="call-seen", daemon=True).start()

    def _started(self, code: CodeType, _offset: int) -> object:
        if code.co_filename.startswith(HERE):
            self._seen.add(f"{code.co_filename.removeprefix(HERE)}:{code.co_qualname}")
        return sys.monitoring.DISABLE

    def _loop(self, every: float) -> None:
        while True:
            time.sleep(every)
            try:
                self.save()
            except Exception:
                log.exception("callseen: not saved")

    def save(self) -> None:
        """Write the union of this run and the earlier ones, when there is a new name."""
        known = read_json(self._path)
        known = known if isinstance(known, dict) else {}
        new = {name: time.strftime("%Y-%m-%d") for name in tuple(self._seen) if name not in known}
        if new:
            write_json(self._path, dict(sorted((known | new).items())))
