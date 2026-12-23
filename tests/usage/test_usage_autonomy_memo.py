"""A card's autonomy numbers are read again only when one of its files changed (usage/autonomy.py `_card`)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.usage import autonomy

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_an_untouched_card_is_not_read_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = tmp_path / "abcd1234-0"
    store.save(run, store.RunState(task_id=run.name, stage="shipped", updated=1_000_000.0))
    (run / "interventions.jsonl").write_text("")
    calls: list[object] = []
    real = autonomy._tally_card
    monkeypatch.setattr(autonomy, "_tally_card", lambda t, d, s: calls.append(d) or real(t, d, s))
    first = autonomy.autonomy_summary(tmp_path)
    assert autonomy.autonomy_summary(tmp_path) == first
    assert len(calls) == 1
    assert first["done_unassisted"]["count"] == 1
    with (run / "interventions.jsonl").open("a") as out:  # his click, written in place
        out.write(json.dumps({"at": 1.0, "kind": "send"}) + "\n")
    assert autonomy.autonomy_summary(tmp_path)["done_unassisted"]["count"] == 0
