"""When a session started: the first time its transcript names, which no later write changes."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Final

HEAD: Final = 65536  # bytes: a session's first records, one of them his whole first prompt
_TIME: Final = re.compile(rb'"timestamp":\s*"([^"]+)"')
_known: dict[str, float] = {}


def started(path: str) -> float | None:
    """Return the epoch of the transcript's first record; None while it has none or cannot be read."""
    if path not in _known:
        try:
            with Path(path).open("rb") as transcript:
                found = _TIME.search(transcript.read(HEAD))
            if found is None:
                return None
            _known[path] = datetime.fromisoformat(found.group(1).decode()).timestamp()
        except (OSError, ValueError):
            return None
    return _known[path]
