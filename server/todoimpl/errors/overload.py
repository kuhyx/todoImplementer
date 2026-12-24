"""The one record of all that was slow only because the PC was full (kuhy, 2026-12-24).

Builds count in the board's own report (`runner/heavybuild.py`). An app whose window froze while the PC stood
still reports `KIND` through the shared ingest (`~/src/utils`: gatelock `_freeze.py`, `app_errors`), so each app has
a record of its own. The board folds them into ONE record of its own, so there is ONE ticket, with one count.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .record import AppError
    from .sources import Source

APP = "todoimplementer"
BOARD = "kuhyx/todoImplementer"
SIGNATURE = "pc-overloaded"
KIND = "pc.overload"
MESSAGE = "the PC was too full: builds took over 60 s, or an app's window froze, only because of other work on it"
SECONDS = 19  # the length of `2026-12-24T09:52:03`: the sources write the zone and the fraction in two ways


def fold(found: list[tuple[Source, AppError]]) -> list[tuple[Source, AppError]]:
    """Return the records with every `KIND` one added up in the first; its detail is the newest one's."""
    full = [(source, record) for source, record in found if record.kind == KIND]
    if not full:
        return found
    records = [record for _source, record in full]
    newest = max(records, key=lambda r: r.last_seen[:SECONDS])
    detail = newest.detail if newest.app == APP else f"last: {newest.app}, {newest.detail or newest.message}"
    one = replace(
        newest, app=APP, repo=BOARD, signature=SIGNATURE, message=MESSAGE, detail=detail, build=0, top_frame=None,
        version_name=None, count=sum(r.count for r in records), open=any(r.open for r in records),
        first_seen=min((r.first_seen for r in records), key=lambda at: at[:SECONDS]),
    )  # fmt: skip
    return [pair for pair in found if pair[1].kind != KIND] + [(full[0][0], one)]
