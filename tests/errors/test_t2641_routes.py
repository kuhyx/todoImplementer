"""T2641: each error ticket goes where kuhy's route says (kuhy, 2026-11-30).

archived repo -> not tracked; since T2687 (kuhy, 2026-12-08) every other ticket, private or public, of any
kind, goes on the ONE automatic note on Sonnet (before: a private note on Haiku, a free note, repo cards).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from errfakes import kartka_entry
from test_t2623_loop_files_reds import _loop
from test_t2623_one_nolimit_note import APP, RED, Card, Creator, ItemRef, Retire, as_card, ticket
from todoimpl.board.state import RunState, run_dir, save
from todoimpl.errors import archive, ledger, offfree, onenote, route
from todoimpl.repotask.model import Part
from todoimpl.runner import freeok
from todoimpl.todo_mcp.client import TodoClient
from todoimpl.todo_mcp.items import sections
from todoimpl.umbrella import note
from todoimpl.umbrella.store import child_dir

if TYPE_CHECKING:
    from pathlib import Path

    from fake_todo_mcp import FakeTodoMcp
    from loopfakes import World
    from todoimpl.service.cards import CardTask

PUBLIC, PRIVATE, GONE = "kuhyx/alpha", "kuhyx/herosi", "kuhyx/sims3-clone"


@pytest.fixture(autouse=True)
def _repos(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make alpha and kartka public, herosi private; sims3-clone is archived."""
    monkeypatch.setattr(freeok, "public", lambda repo: repo in {PUBLIC, "kuhyx/kartka", GONE})
    monkeypatch.setattr(archive, "listing", lambda: {GONE: True, PUBLIC: False})


def test_t2641_the_route_of_each_kind_of_ticket() -> None:
    assert route.of_key(GONE, "sims3:nolimit-0a1b2c3d4e") == route.ARCHIVED
    for repo, key in [
        (PRIVATE, "herosi:02b0d43d9f"),
        (PRIVATE, "herosi:nolimit-0a1b2c3d4e"),
        (PUBLIC, "alpha:nolimit-0a1b2c3d4e"),
        (PUBLIC, "alpha:heavy-flutter-build"),
        (PUBLIC, "alpha:slow-gate-test-s3"),
        (PUBLIC, "kartka:02b0d43d9f"),
        (PUBLIC, "todoimplementer:slow-gate-s1"),
    ]:
        assert route.of_key(repo, key) == route.AUTO, key  # T2687: one note, whatever kind or repo
    assert route.of_text(PUBLIC, "no ticket here") is None
    assert route.of_text(PUBLIC, f"Error-Signature: {RED}\nError-Signature: {APP}") == route.AUTO


def test_t2641_the_archived_cache_lists_once_and_asks_only_the_rest() -> None:
    archive.forget()
    listed, asked, now = [], [], [0.0]

    def listing() -> dict[str, bool]:
        listed.append(1)
        return {"kuhyx/a": True, "kuhyx/b": False}

    def ask(repo: str) -> bool:
        asked.append(repo)
        return repo == "Sepci0/cleanup-plate"

    def a(repo: str) -> bool:
        return archive.archived(repo, clock=lambda: now[0], listed=listing, ask=ask)

    assert a("kuhyx/A")
    assert not a("kuhyx/b")
    assert a("Sepci0/cleanup-plate")
    assert a("Sepci0/cleanup-plate")
    assert not a(None)
    assert (len(listed), asked) == (1, ["Sepci0/cleanup-plate"])
    now[0] = archive.TTL + 1
    assert a("kuhyx/a")
    assert len(listed) == 2


def test_t2641_a_listing_that_fails_reads_live_and_is_tried_again_soon() -> None:
    archive.forget()
    now, listed = [0.0], []

    def listing() -> None:
        listed.append(1)

    def a(repo: str) -> bool:
        return archive.archived(repo, clock=lambda: now[0], listed=listing, ask=lambda _r: False)

    assert not a("kuhyx/a")
    assert not a("kuhyx/a")
    assert len(listed) == 1
    now[0] = archive.RETRY + 1
    assert not a("kuhyx/a")
    assert len(listed) == 2


def test_t2641_an_archived_repo_s_error_is_not_filed_and_its_ledger_entry_goes(
    world: World, fake: FakeTodoMcp, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.entries(kartka_entry("nolimit-0a1b2c3d4e"))
    made: list[str] = []
    loop = _loop(world, fake, made, free=True)
    loop.tick()
    (key,) = ledger.load(world.rig.root)
    monkeypatch.setattr(archive, "listing", lambda: {"kuhyx/kartka": True})  # kuhy archived kartka since
    archive.forget()
    loop.tick()
    assert key not in ledger.load(world.rig.root)


def test_t2641_an_archived_repo_s_new_error_is_never_filed(
    world: World, fake: FakeTodoMcp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(archive, "listing", lambda: {"kuhyx/kartka": True})
    archive.forget()
    world.entries(kartka_entry("nolimit-0a1b2c3d4e"), kartka_entry())
    made: list[str] = []
    _loop(world, fake, made, free=True).tick()
    assert (made, world.tools("add_task"), ledger.load(world.rig.root)) == ([], [], {})


def test_t2641_an_archived_repo_s_ticket_parts_close(fake: FakeTodoMcp, tmp_path: Path) -> None:
    client = TodoClient(fake.url, fake.token)
    rows = [("kuhy's own", "do a thing"), ("Fix sims3", ticket(RED, GONE))]
    repo_note = fake.seed_sections(GONE, rows)
    parts = tuple(
        Part(f"{repo_note[:8]}-{i}", repo_note, i, title, text, "low", None, human=False, held=False)
        for i, (title, text) in enumerate(rows)
    )
    card = as_card(Card("sims3000-0", "todo", "", GONE, ItemRef(repo_note[:8]), parts))
    assert offfree.archived(tmp_path, [card], client) == 1
    assert [s.title for s in sections(fake.store.notes[repo_note].text) if not s.done] == ["kuhy's own"]
    live = as_card(Card("alpha000-0", "todo", "", PUBLIC, ItemRef(repo_note[:8]), parts))
    assert offfree.archived(tmp_path, [live], client) == 0


def test_t2641_a_ticket_on_a_cross_repo_umbrella_leaves_and_the_emptied_umbrella_closes(
    fake: FakeTodoMcp, tmp_path: Path
) -> None:
    client, retire = TodoClient(fake.url, fake.token), Retire()
    kid = ticket(APP, "kuhyx/kartka")
    old = f"Umbrella: per-repo\n- [ ] kuhyx/kartka (aaaa1111)\n## kuhyx/kartka (aaaa1111)\n{kid}"
    umb = fake.seed(None, "Fix kartka's reader waits", old)
    card = as_card(Card(f"{umb[:8]}-0", "todo", old, None, ItemRef(umb[:8])))
    assert offfree.evict(tmp_path, [card], client, retire) == 1
    (kid,) = note.children(fake.store.notes[umb].text)
    assert kid.dropped  # `ticket.find` reads it gone: the loop files it on kartka's card, on Sonnet
    assert fake.store.notes[umb].status == "done"


def test_t2641_a_kuhy_child_of_an_umbrella_stays(fake: FakeTodoMcp, tmp_path: Path) -> None:
    client = TodoClient(fake.url, fake.token)
    old = "Umbrella: per-repo\n- [ ] kuhyx/alpha (aaaa1111)\n## kuhyx/alpha (aaaa1111)\nMake it faster."
    umb = fake.seed(None, "Speed up", old)
    card = as_card(Card(f"{umb[:8]}-0", "todo", old, None, ItemRef(umb[:8])))
    assert offfree.evict(tmp_path, [card], client) == 0
    assert fake.store.notes[umb].status != "done"


def test_t2687_the_fold_moves_a_private_repo_part_onto_the_automatic_note(
    fake: FakeTodoMcp, tmp_path: Path
) -> None:
    client, create = TodoClient(fake.url, fake.token), Creator(fake)
    rows = [("kuhy's own", "do a thing"), ("Fix herosi", ticket("herosi:02b0d43d9f", PRIVATE))]
    repo_note = fake.seed_sections(PRIVATE, rows)
    parts = tuple(
        Part(f"{repo_note[:8]}-{i}", repo_note, i, title, text, "low", None, human=False, held=False)
        for i, (title, text) in enumerate(rows)
    )
    card = as_card(Card("herosi00-0", "todo", "", PRIVATE, ItemRef(repo_note[:8]), parts))
    ports = onenote.Ports(create=create)
    assert onenote.fold(tmp_path, [card], client, ports, onenote.FREE) == 0  # never onto the old free note
    assert onenote.fold(tmp_path, [card], client, ports, onenote.AUTO) == 1
    (one,) = create.made
    title, _, body = fake.store.notes[one].text.partition("\n\n")
    assert title == onenote.AUTO.title
    assert note.tier(body) == note.SONNET_TIER
    assert onenote.held(body) == {"herosi:02b0d43d9f"}
    assert [s.title for s in sections(fake.store.notes[repo_note].text) if not s.done] == ["kuhy's own"]


def test_t2641_a_child_left_mid_stage_under_a_paused_umbrella_leaves(
    fake: FakeTodoMcp, tmp_path: Path
) -> None:
    """Live: a Haiku-merged umbrella `paused_limit`, its child's state still `implement`: nothing runs it."""
    client = TodoClient(fake.url, fake.token)
    kid = ticket(APP, "kuhyx/kartka")
    old = f"Umbrella: per-repo\n- [ ] kuhyx/kartka (aaaa1111)\n## kuhyx/kartka (aaaa1111)\n{kid}"
    umb = fake.seed(None, "Fix kartka's reader waits", old)
    card_id = f"{umb[:8]}-0"
    (child,) = note.children(old, umb[:8])
    save(child_dir(run_dir(tmp_path, card_id), child.cid), RunState(task_id=child.cid, stage="implement"))
    save(run_dir(tmp_path, card_id), RunState(task_id=card_id, stage="implement"))
    card = as_card(Card(card_id, "todo", old, None, ItemRef(umb[:8])))
    assert offfree.evict(tmp_path, [card], client, Retire(drives={card_id})) == 0  # its drive runs the child
    save(run_dir(tmp_path, card_id), RunState(task_id=card_id, stage="paused_limit"))
    assert offfree.evict(tmp_path, [card], client, Retire(drives={card_id})) == 1


def _private_card(fake: FakeTodoMcp, tmp_path: Path, rows: list[tuple[str, str]]) -> tuple[str, CardTask]:
    repo_note = fake.seed_sections(PRIVATE, rows)
    parts = tuple(
        Part(f"{repo_note[:8]}-{i}", repo_note, i, title, text, "low", None, human=False, held=False)
        for i, (title, text) in enumerate(rows)
    )
    save(run_dir(tmp_path, "herosi00-0"), RunState(task_id="herosi00-0", stage="plan"))  # queued, no drive
    return repo_note, as_card(Card("herosi00-0", "todo", "", PRIVATE, ItemRef(repo_note[:8]), parts))


def test_t2641_an_idle_card_of_only_private_tickets_gives_them_all_up(
    fake: FakeTodoMcp, tmp_path: Path
) -> None:
    """Live: private signal-bot sat queued at `plan` with only its three no-limit reds."""
    client, retire = TodoClient(fake.url, fake.token), Retire()
    rows = [
        ("Fix herosi", ticket("herosi:nolimit-0a1b2c3d4e", PRIVATE)),
        ("Fix it", ticket("herosi:02b0d43d9f")),
    ]
    repo_note, card = _private_card(fake, tmp_path, rows)
    ports = onenote.Ports(retire=Retire(drives={"herosi00-0"}), create=Creator(fake))
    assert onenote.fold(tmp_path, [card], client, ports, onenote.AUTO) == 0  # its drive runs: it waits
    ports = onenote.Ports(retire=retire, create=Creator(fake))
    assert onenote.fold(tmp_path, [card], client, ports, onenote.AUTO) == 2
    assert [s.title for s in sections(fake.store.notes[repo_note].text) if not s.done] == []
    assert retire.retired == ["herosi00-0"]


def test_t2687_an_idle_card_with_a_kuhy_part_gives_up_its_ticket_and_keeps_kuhys(
    fake: FakeTodoMcp, tmp_path: Path
) -> None:
    """Kuhy's own task stays a note of its own; the automatic ticket leaves for the automatic note (T2687)."""
    client, retire = TodoClient(fake.url, fake.token), Retire()
    rows = [("kuhy's own", "do a thing"), ("Fix herosi", ticket("herosi:02b0d43d9f", PRIVATE))]
    repo_note, card = _private_card(fake, tmp_path, rows)
    ports = onenote.Ports(retire=Retire(drives={"herosi00-0"}), create=Creator(fake))
    assert onenote.fold(tmp_path, [card], client, ports, onenote.AUTO) == 0  # its drive runs: it waits
    ports = onenote.Ports(retire=retire, create=Creator(fake))
    assert onenote.fold(tmp_path, [card], client, ports, onenote.AUTO) == 1
    assert [s.title for s in sections(fake.store.notes[repo_note].text) if not s.done] == ["kuhy's own"]
    assert retire.retired == []  # kuhy's part still runs on this card
