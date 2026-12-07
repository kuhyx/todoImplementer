"""The transcript scanner's parse cache, kept on disk so a restart starts warm (kuhy, 2026-12-07).

The Sessions page asks for the list every 10 s, and the relay every 5 s. A warm scan only stats each
transcript (about 40 ms for 9000 files). But every restart emptied the cache, so the next request parsed
every transcript again: 6 s on an idle PC, 21 s and 30 s under load, and a deploy restarts the server often
(four times in 40 minutes on 2026-12-07). The cache now goes to a file: loaded on the first scan, written at
most every `SAVE_EVERY` s when it changed. Rows are keyed by `(mtime_ns, size)` as in memory, so a transcript
written while the server was down is parsed again. A missing, torn or old-format file starts the cache empty.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any, Final

from todoimpl import atomic, fastjson
from todoimpl.sessions.parse import Session

SAVE_EVERY: Final = 30.0
FIELDS: Final = tuple(f.name for f in dataclasses.fields(Session))  # a changed Session drops an old file

Entry = tuple[tuple[int, int], Session | None]


def load(path: Path) -> dict[str, Entry]:
    """Return the cache saved at `path`; empty when it is missing, unreadable or of another format."""
    try:
        data = fastjson.loads(path.read_bytes())
    except OSError, ValueError:
        return {}
    if not isinstance(data, dict) or tuple(data.get("fields") or ()) != FIELDS:
        return {}
    out: dict[str, Entry] = {}
    for row in data.get("rows") or ():
        try:
            name, mtime_ns, size, values = row
            session = None if values is None else Session(*values)
            out[str(name)] = ((int(mtime_ns), int(size)), session)
        except TypeError, ValueError:
            continue
    return out


def save(path: Path, cache: dict[str, Entry]) -> None:
    """Write the cache to `path` (atomic; a cache, so no fsync)."""
    rows: list[list[Any]] = [
        [name, key[0], key[1], None if session is None else list(dataclasses.astuple(session))]
        for name, (key, session) in cache.items()
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic.write_text(
        path, json.dumps({"fields": FIELDS, "rows": rows}, separators=(",", ":")), durable=False
    )
