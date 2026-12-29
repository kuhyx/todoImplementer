"""The board offers only repos that exist (kuhy, 2026-12-29: focus-guard was offered, then could not start)."""

import pytest
from todoimpl.board import retired
from todoimpl.board.offered import gone, offered

LIVE = ["kuhyx/cv", "kuhyx/phone-focus-mode", "kuhyx/todoImplementer"]


def test_a_deleted_repo_with_cards_is_not_offered() -> None:
    cards = ["kuhyx/focus-guard", "kuhyx/phone-focus-mode", None, "Sepci0/cleanup-plate"]
    assert offered(cards, LIVE) == ["Sepci0/cleanup-plate", *LIVE]


def test_with_no_listing_ever_every_card_repo_stays() -> None:
    assert offered(["kuhyx/b", "kuhyx/a", None], []) == ["kuhyx/a", "kuhyx/b"]


def test_only_a_retired_repo_is_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(retired, "ask", lambda _archive: frozenset({"focus-guard", "cv"}))
    assert "pick another repo" in str(gone("kuhyx/focus-guard", LIVE))
    assert gone("kuhyx/CV", LIVE) is None  # archived once, and a new one is live
    assert gone("kuhyx/brand-new", LIVE) is None  # a new project: Start creates it (T2377)
