"""Done manually on a ticket card: an umbrella's open boxes are ticked, the closed tickets' errors ship.

Since 08427c9 nothing else marked them: the umbrella kept every box open and its errors stayed `ticket`.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from todoimpl.errors import ledger, shipmark
from todoimpl.service import ItemView
from todoimpl.todo_mcp.client import TodoClient
from todoimpl.umbrella import note

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from servicefakes import Rig

BODY = """Automatic tasks
Umbrella: per-repo
- [ ] kuhyx/alpha (aaaa1111)
- [x] kuhyx/beta (bbbb2222)
- [-] kuhyx/gamma (cccc3333)
- [ ] kuhyx/delta (dddd4444)
## kuhyx/alpha (aaaa1111)
Fix alpha
Error-Signature: alpha:one
## kuhyx/beta (bbbb2222)
Fix beta
Error-Signature: beta:two
## kuhyx/gamma (cccc3333)
Fix gamma (moved onto another note)
Error-Signature: gamma:three
## kuhyx/delta (dddd4444)
Fix delta
Error-Signature: delta:four
"""
HEAD = "d" * 40


def _states(root: Path, keys: list[str], wanted: dict[str, str]) -> dict[str, str]:
    end = time.time() + 10
    while True:  # the marks are written on a thread of their own
        states = {key: ledger.load(root)[key]["state"] for key in keys}
        if states == wanted or time.time() > end:
            return states
        time.sleep(0.02)


def test_an_umbrella_ticks_its_open_boxes_and_ships_their_errors(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shipmark, "origin_head", lambda _repo: HEAD)
    keys = ["alpha:one", "beta:two", "gamma:three", "delta:four"]
    for key in keys:
        ledger.put(rig.root, key, state="ticket", repo=f"kuhyx/{key.partition(':')[0]}", title=key)
    card = rig.note("Automatic tasks", BODY, repo="kuhyx/hub")
    client = TodoClient(rig.fake.url, rig.fake.token)
    ItemView(client, rig.backend.cache, rig.root).done_manually(card, "done manually: test")
    task = client.get_task(card.partition("-")[0])
    assert task.status == "done"
    assert [mark for _repo, _key, mark in note.boxes(task.body)] == ["x", "x", "-", "x"]
    wanted = {"alpha:one": "shipped", "beta:two": "ticket", "gamma:three": "ticket", "delta:four": "shipped"}
    assert _states(rig.root, keys, wanted) == wanted  # a ticked or dropped child was not closed by this click
    assert ledger.load(rig.root)["alpha:one"]["commit"] == HEAD


def test_a_ticket_notes_section_ships_its_error(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shipmark, "origin_head", lambda _repo: HEAD)
    ledger.put(rig.root, "demo:x1", state="ticket", repo="kuhyx/demo", title="x")
    card = rig.note("demo todos", "## Fix x\nError-Signature: demo:x1")
    ItemView(TodoClient(rig.fake.url, rig.fake.token), rig.backend.cache, rig.root).done_manually(card, "ev")
    assert _states(rig.root, ["demo:x1"], {"demo:x1": "shipped"}) == {"demo:x1": "shipped"}
