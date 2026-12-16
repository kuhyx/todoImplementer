"""T2690: a failed gh ask keeps the last archive listing, so a retired repo never reads live for a blip.

Live 2026-12-14 21:13 (a boot two minutes earlier, no network yet) and 2026-12-16 10:50 (sessions rewriting
the hosts file): a failed ask erased the listing, the 20 repos kuhy put in kuhyx/archive read as live for
`RETRY`, and the errors loop filed their 28 open no-limit reds again on a new automatic note (21e623da,
2d363fad), each worked by a Sonnet session that could only close them.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from todoimpl.board import retired
from todoimpl.errors import archive, route

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, frozenset[str] | None]:
    """GitHub's answer per archive, None for no answer; the listing cache lives in tmp_path."""
    said: dict[str, frozenset[str] | None] = {"archive": frozenset({"platformer"}), "archive-private": frozenset()}
    monkeypatch.setenv("TODOIMPL_RETIRED_CACHE", str(tmp_path / "archive-folders.json"))
    monkeypatch.setattr(retired, "ask", lambda name: said[name])
    return said


def test_t2690_a_failed_recheck_keeps_a_retired_repo_retired(gh: dict[str, frozenset[str] | None]) -> None:
    assert retired.reason("kuhyx/platformer", now=0.0) is not None
    gh["archive"] = None  # gh stops answering
    assert retired.reason("kuhyx/platformer", now=retired.RECHECK + 1.0) is not None
    assert retired.reason("kuhyx/platformer", now=retired.TTL + 1.0) is not None
    gh["archive"] = frozenset()  # gh answers again: kuhy took it back out of the archive
    assert retired.reason("kuhyx/platformer", now=retired.TTL + retired.RETRY + 2.0) is None


def test_t2690_a_failed_ask_is_not_repeated_before_retry(
    gh: dict[str, frozenset[str] | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    retired.reason("kuhyx/platformer", now=0.0)
    gh["archive"] = None

    def ask(name: str) -> frozenset[str] | None:
        asked.append(name)
        return gh[name]

    monkeypatch.setattr(retired, "ask", ask)
    for second in range(1, 50):
        retired.reason("kuhyx/platformer", now=retired.RECHECK + second)
    assert asked == ["archive"]  # one ask, then the kept listing until RETRY
    retired.reason("kuhyx/platformer", now=retired.RECHECK + retired.RETRY + 2.0)
    assert asked == ["archive", "archive"]


def test_t2690_a_fresh_process_reads_the_listing_kept_on_disk(
    gh: dict[str, frozenset[str] | None], tmp_path: Path
) -> None:
    retired.reason("kuhyx/platformer", now=0.0)
    assert json.loads((tmp_path / "archive-folders.json").read_text())["archive"] == ["platformer"]
    retired.forget()  # a restart (or a boot) with no network yet
    archive.forget()
    gh["archive"] = None
    assert retired.reason("kuhyx/platformer", now=0.0) is not None
    assert archive.archived("kuhyx/platformer")
    assert route.of_key("kuhyx/platformer", "nolimit-gate") == route.ARCHIVED  # the loop files nothing


def test_t2690_with_nothing_kept_a_repo_still_reads_live(gh: dict[str, frozenset[str] | None]) -> None:
    gh["archive"] = None
    assert retired.reason("kuhyx/platformer", now=0.0) is None
