"""T2633, T2641, T2687: a private repo's red goes on the one automatic note like any other ticket.

Live (2026-11-29): herosi (private) sat on the one no-limit note `paused_limit` for days: the free models
never run a private repo. T2641 gave private repos a note of their own on Haiku. Since T2687 (kuhy,
2026-12-08: "regardless of type or repo or private/public") every ticket goes on the ONE automatic note, run by
Sonnet, so a private child is never misplaced there; only an archived repo's child leaves it (`offfree.evict`
drops it once it rests), and the fold moves a private red of an old umbrella in like any other.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest
from errfakes import kartka_entry
from test_t2623_loop_files_reds import _loop
from test_t2623_one_nolimit_note import RED, RED2, Card, Creator, ItemRef, as_card, ticket
from todoimpl.board.state import RunState, run_dir, save
from todoimpl.errors import archive, offfree, onenote
from todoimpl.errors import ticket as tickets
from todoimpl.runner import freeok
from todoimpl.todo_mcp.client import TodoClient
from todoimpl.umbrella import note
from todoimpl.umbrella.store import child_dir

if TYPE_CHECKING:
    from pathlib import Path

    from fake_todo_mcp import FakeTodoMcp
    from loopfakes import World
    from todoimpl.service.cards import CardTask

PUBLIC = "kuhyx/alpha"
PRIVATE = "kuhyx/herosi"
ARCHIVED = "kuhyx/europe-county-map"


def _held(body: str, key: str) -> bool:
    """Say whether `ticket.find` reads `key` as held by an open umbrella card with this body."""
    card = SimpleNamespace(id="u-0", status="todo", parts=(), item=ItemRef("u"), title="x", body=body)
    return tickets.find([cast("CardTask", card)], key) is not None


@pytest.fixture(autouse=True)
def _alpha_public(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make only alpha public: every other repo counts as private (unknown is private too)."""
    monkeypatch.setattr(freeok, "public", lambda repo: repo == PUBLIC)
    monkeypatch.setattr(archive, "archived", lambda repo, **_kw: repo == ARCHIVED)


def test_t2687_the_loop_files_a_private_red_on_the_automatic_note(world: World, fake: FakeTodoMcp) -> None:
    world.entries(kartka_entry("nolimit-0a1b2c3d4e"))  # kuhyx/kartka: private here
    made: list[str] = []
    _loop(world, fake, made, free=True).tick()
    assert world.tools("add_task") == []  # not a part of the repo's card
    (one,) = made
    title, _, body = fake.store.notes[one].text.partition("\n\n")
    assert title == onenote.AUTO.title
    assert note.tier(body) == note.SONNET_TIER  # Sonnet, not Haiku (T2687)
    assert [k.repo for k in note.children(body)] == ["kuhyx/kartka"]


def _one(fake: FakeTodoMcp, tmp_path: Path) -> tuple[TodoClient, str, Card]:
    client = TodoClient(fake.url, fake.token)
    reds = [
        onenote.entry(PRIVATE, "Fix herosi", ticket(RED, PRIVATE)),
        onenote.entry(ARCHIVED, "Fix europe-county-map", ticket(RED2, ARCHIVED)),
    ]
    one = onenote.file(client, tmp_path, reds, Creator(fake))
    assert one is not None
    body = client.get_task(one).body
    return client, one, Card(f"{one[:8]}-0", "todo", body, None, ItemRef(one[:8]))


def test_t2687_a_resting_private_child_stays_an_archived_one_leaves(
    fake: FakeTodoMcp, tmp_path: Path
) -> None:
    client, one, card = _one(fake, tmp_path)
    assert _held(card.body, RED) and _held(card.body, RED2)
    assert offfree.evict(tmp_path, [as_card(card)], client) == 1
    body = client.get_task(one).body
    assert [(k.repo, k.done, k.dropped) for k in note.children(body)] == [
        (PRIVATE, False, False),  # private: its place is the automatic note (T2687)
        (ARCHIVED, True, True),
    ]
    assert _held(body, RED) and not _held(body, RED2)
    left = as_card(Card(card.id, "todo", body, None, card.item))
    assert offfree.evict(tmp_path, [left], client) == 0


def test_t2687_an_archived_child_mid_turn_stays_until_it_rests(fake: FakeTodoMcp, tmp_path: Path) -> None:
    client, _one_id, card = _one(fake, tmp_path)
    kid = note.children(card.body, card.id.partition("-")[0])[1]
    save(child_dir(run_dir(tmp_path, card.id), kid.cid), RunState(task_id=kid.cid, stage="implement"))
    assert offfree.evict(tmp_path, [as_card(card)], client) == 0
    save(child_dir(run_dir(tmp_path, card.id), kid.cid), RunState(task_id=kid.cid, stage="paused_limit"))
    assert offfree.evict(tmp_path, [as_card(card)], client) == 1


def test_t2687_the_fold_moves_a_private_red_in(fake: FakeTodoMcp, tmp_path: Path) -> None:
    client = TodoClient(fake.url, fake.token)
    old = note.add_children("Umbrella: per-repo", [(PRIVATE, "a1b2c3d4", ticket(RED2, PRIVATE))])
    umb = fake.seed(None, "Fix nolimit.red in herosi", old)
    card = as_card(Card(f"{umb[:8]}-0", "todo", old, None, ItemRef(umb[:8])))
    creator = Creator(fake)
    assert onenote.fold(tmp_path, [card], client, onenote.Ports(create=creator)) == 1
    (one,) = creator.made
    assert [k.repo for k in note.children(client.get_task(one).body)] == [PRIVATE]
