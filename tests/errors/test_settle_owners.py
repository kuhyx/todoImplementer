"""settle_owners: an app with several sources settles through the one with hooks (kartka's two sources)."""

from __future__ import annotations

from pathlib import Path

from todoimpl.errors.loop import settle_owners
from todoimpl.errors.sources import Source

HOOKED = Source("kartka", "kuhyx/kartka", "kartka", Path("/s.json"), ("run.sh", "resolve", "{signature}"), ("git",))
PLAIN = Source("kartka", "", "contract", Path("/k.json"), (), ())
OTHER = Source("tutor", "", "contract", Path("/t.json"), (), ())


def test_hooked_source_wins_in_either_order() -> None:
    assert settle_owners([HOOKED], [PLAIN])["kartka"] is HOOKED
    assert settle_owners([PLAIN], [HOOKED, OTHER])["kartka"] is HOOKED
    assert settle_owners([PLAIN, OTHER])["tutor"] is OTHER


def test_first_plain_source_kept_when_none_has_hooks() -> None:
    second = Source("kartka", "", "contract", Path("/k2.json"), (), ())
    assert settle_owners([PLAIN], [second])["kartka"] is PLAIN
