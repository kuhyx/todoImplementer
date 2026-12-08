"""T2623: every no-limit red is a child of ONE umbrella note (kuhy, 2026-11-29).

The live board had about thirty "Fix nolimit.red ..." cards: per-repo tickets Haiku merged into many umbrellas.
Since T2687 (kuhy, 2026-12-08) that one note is the automatic note (`onenote.AUTO`, `Tier: sonnet`), and it
takes every automatic ticket, an app error too; nothing runs on the free models.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

import pytest
from todoimpl.board.state import RunState, run_dir, save
from todoimpl.errors import marks, onenote
from todoimpl.repotask.model import Part
from todoimpl.runner import freeok
from todoimpl.todo_mcp.client import TodoClient
from todoimpl.todo_mcp.items import sections
from todoimpl.todo_mcp.model import TodoError
from todoimpl.umbrella import note

if TYPE_CHECKING:
    from pathlib import Path

    from fake_todo_mcp import FakeTodoMcp
    from todoimpl.service.cards import CardTask

RED = "todoimplementer:nolimit-0a1b2c3d4e"
RED2 = "todoimplementer:nolimit-9f8e7d6c5b"
APP = "kartka:02b0d43d9f"


@pytest.fixture(autouse=True)
def _public(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every repo here is public: a private repo's red never goes on the one note (T2633)."""
    monkeypatch.setattr(freeok, "public", lambda _repo: True)


def ticket(key: str, repo: str = "kuhyx/alpha") -> str:
    return f"Fix {repo.split('/')[1]}: nolimit.red it\n\nError: nolimit.red: red\nError-Signature: {key}"


class Creator:
    """The todo CLI's stand-in: seeds a repo-less note the way the real app splits `# title` off."""

    def __init__(self, fake: FakeTodoMcp) -> None:
        self.fake, self.made = fake, []

    def __call__(self, text: str) -> str:
        head, _, body = text.partition("\n")
        made = self.fake.seed(None, head.removeprefix("# "), body)
        self.made.append(made)
        return made


@dataclass
class Retire:
    drives: set[str] = field(default_factory=set)
    retired: list[str] = field(default_factory=list)

    def driving(self, card: str) -> bool:
        return card in self.drives

    def retire(self, card: str) -> None:
        self.retired.append(card)


@dataclass(frozen=True)
class ItemRef:
    note_id: str


@dataclass(frozen=True)
class Card:
    id: str
    status: str
    body: str
    repo: str | None
    item: ItemRef
    parts: tuple[Part, ...] = ()


def as_card(card: Card) -> CardTask:
    return cast("CardTask", card)


def the_one(fake: FakeTodoMcp) -> list[str]:
    return [n.text for n in fake.store.notes.values() if onenote.AUTO.title in n.text]


def test_t2623_marks_tell_a_no_limit_red_from_an_app_error() -> None:
    assert marks.nolimit_key(RED)
    assert not marks.nolimit_key(APP)
    assert marks.nolimit_only(ticket(RED))
    assert not marks.nolimit_only("no ticket at all")
    assert not marks.nolimit_only(ticket(RED) + f"\nError-Signature: {APP}")
    assert marks.free_ok("kuhy's own note") and not marks.free_ok(ticket(RED))  # T2687: Sonnet, never free
    assert not marks.free_ok(f"Error-Signature: {APP}")


def test_t2623_the_note_text_is_a_free_umbrella_and_grows_without_repeats() -> None:
    first = onenote.entry("kuhyx/alpha", "Fix alpha", ticket(RED))
    body = onenote.text([first]).partition("\n")[2]  # as the todo app stores it: no `# title` line
    assert onenote.is_one(body) and note.tier(body) == note.SONNET_TIER
    second = onenote.entry("kuhyx/beta", "Fix beta", ticket(RED2, "kuhyx/beta"))
    grown = onenote.grow(onenote.grow(body, [first, second]), [second])
    kids = note.children(grown, "abcd1234")
    assert [(k.repo, k.cid, k.done) for k in kids] == [
        ("kuhyx/alpha", "abcd1234-1", False),
        ("kuhyx/beta", "abcd1234-2", False),
    ]
    assert onenote.held(grown) == {RED, RED2}
    assert [b[0] for b in note.boxes(grown)] == ["kuhyx/alpha", "kuhyx/beta"]
    assert not onenote.is_one(note.add_children("Umbrella: per-repo", []))


def test_t2623_a_shipped_red_seen_again_gets_a_new_child(fake: FakeTodoMcp, tmp_path: Path) -> None:
    client, create = TodoClient(fake.url, fake.token), Creator(fake)
    red = onenote.entry("kuhyx/alpha", "Fix alpha", ticket(RED))
    one = onenote.file(client, tmp_path, [red], create)
    assert one is not None
    kid = note.children(client.get_task(one).body)[0]
    client.tick_child(one, kid.label)
    assert onenote.file(client, tmp_path, [red], create) == one
    kids = note.children(client.get_task(one).body)
    assert [k.done for k in kids] == [True, False]
    assert len(create.made) == 1


def test_t2623_file_makes_the_note_once_and_finds_it_again(fake: FakeTodoMcp, tmp_path: Path) -> None:
    client, create = TodoClient(fake.url, fake.token), Creator(fake)
    assert onenote.file(client, tmp_path, [], create) is None
    one = onenote.file(client, tmp_path, [onenote.entry("kuhyx/alpha", "Fix alpha", ticket(RED))], create)
    (tmp_path / onenote.AUTO.file).unlink()  # a lost id: the repo-less list finds the note by its title
    again = onenote.file(client, tmp_path, [onenote.entry("kuhyx/beta", "Fix b", ticket(RED2))], create)
    assert one == again
    assert len(create.made) == 1
    assert onenote.held(client.get_task(one).body) == {RED, RED2}


def test_t2623_a_new_note_that_does_not_read_back_raises(fake: FakeTodoMcp, tmp_path: Path) -> None:
    client = TodoClient(fake.url, fake.token)
    with pytest.raises(TodoError):
        onenote.file(
            client, tmp_path, [onenote.entry("kuhyx/a", "x", ticket(RED))], lambda _t: fake.seed(None, "x")
        )
    assert onenote.find(client, tmp_path) is None  # its id is kept, but it is not the one note


def test_t2623_fold_moves_umbrella_children_and_repo_parts_into_the_one_note(
    fake: FakeTodoMcp, tmp_path: Path
) -> None:
    client, create, retire = TodoClient(fake.url, fake.token), Creator(fake), Retire()
    old = "\n".join(
        [
            "Umbrella: per-repo",
            "- [ ] kuhyx/alpha (aaaa1111)",
            "- [ ] kuhyx/beta (bbbb2222)",
            "## kuhyx/alpha (aaaa1111)",
            ticket(RED),
            "## kuhyx/beta (bbbb2222)",
            ticket(RED2, "kuhyx/beta"),
        ]
    )
    umb = fake.seed(None, "Fix nolimit.red in alpha and beta", old)
    third = "todoimplementer:nolimit-1111111111"
    repo_note = fake.seed_sections(
        "kuhyx/gamma", [("kuhy's own", "do a thing"), ("Fix gamma", ticket(third))]
    )
    parts = tuple(
        Part(f"{repo_note[:8]}-{i}", repo_note, i, title, text, "low", None, human=False, held=False)
        for i, (title, text) in enumerate([("kuhy's own", "do a thing"), ("Fix gamma", ticket(third))])
    )
    save(run_dir(tmp_path, f"{umb[:8]}-0"), RunState(task_id=f"{umb[:8]}-0", stage="paused_limit"))
    cards = [
        Card(f"{umb[:8]}-0", "todo", old, None, ItemRef(umb[:8])),
        Card("gamma000-0", "todo", "", "kuhyx/gamma", ItemRef(repo_note[:8]), parts),
    ]
    ports = onenote.Ports(retire=retire, create=create)
    assert onenote.fold(tmp_path, [as_card(c) for c in cards], client, ports) == 3
    (one,) = the_one(fake)
    assert onenote.held(one.partition("\n\n")[2]) == {RED, RED2, third}
    assert fake.store.notes[umb].status == "done"
    assert retire.retired == [f"{umb[:8]}-0"]
    assert [s.title for s in sections(fake.store.notes[repo_note].text) if not s.done] == ["kuhy's own"]
    assert onenote.fold(tmp_path, [as_card(c) for c in cards], client, ports) == 0  # nothing left to move


def test_t2623_a_driving_umbrella_keeps_its_children_for_now(fake: FakeTodoMcp, tmp_path: Path) -> None:
    client, create = TodoClient(fake.url, fake.token), Creator(fake)
    old = f"Umbrella: per-repo\n- [ ] kuhyx/alpha (aaaa1111)\n## kuhyx/alpha (aaaa1111)\n{ticket(RED)}"
    umb = fake.seed(None, "Fix nolimit.red in alpha", old)
    card = f"{umb[:8]}-0"
    save(run_dir(tmp_path, card), RunState(task_id=card, stage="implement"))
    ports = onenote.Ports(retire=Retire(drives={card}), create=create)
    assert (
        onenote.fold(tmp_path, [as_card(Card(card, "todo", old, None, ItemRef(umb[:8])))], client, ports) == 0
    )
    assert the_one(fake) == []
    assert fake.store.notes[umb].status != "done"


def test_t2687_an_app_error_child_moves_onto_the_automatic_note(fake: FakeTodoMcp, tmp_path: Path) -> None:
    client, create = TodoClient(fake.url, fake.token), Creator(fake)
    old = f"Umbrella: per-repo\n- [ ] kuhyx/kartka (aaaa1111)\n## kuhyx/kartka (aaaa1111)\n{ticket(APP)}"
    umb = fake.seed(None, "Fix kartka", old)
    card = Card(f"{umb[:8]}-0", "todo", old, None, ItemRef(umb[:8]))
    assert onenote.fold(tmp_path, [as_card(card)], client, onenote.Ports(create=create)) == 1
    assert len(create.made) == 1
    (one,) = the_one(fake)
    assert onenote.held(one.partition("\n\n")[2]) == {APP}


def test_t2687_the_automatic_note_never_goes_free(monkeypatch: pytest.MonkeyPatch) -> None:
    body = onenote.text([onenote.entry("kuhyx/alpha", "Fix alpha", ticket(RED))]).partition("\n")[2]
    monkeypatch.setattr(freeok, "public", lambda repo: repo == "kuhyx/alpha")
    assert not freeok.free_umbrella(body)
    assert not freeok.free_umbrella(body.replace("Tier: sonnet", "Tier: free"))
    assert not freeok.free_text("kuhyx/kartka", f"Error-Signature: {APP}")


class LiveCli(Creator):
    """The real CLI as seen live (2026-11-29): the list shows `# <title>`, the MCP misses the note at first."""

    def __call__(self, text: str) -> str:
        head, _, body = text.partition("\n")
        made = self.fake.seed(None, head, body)  # first line kept raw, as the repo-less list shows it
        self.made.append(made)
        self.fake.force_text("get_task", f"id: no live note with id {made}", is_error=True)
        return made


def test_t2623_a_note_the_mcp_misses_at_first_is_read_again_and_never_made_twice(
    fake: FakeTodoMcp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(onenote, "READ_BACK", (0.0, None))
    client, create = TodoClient(fake.url, fake.token), LiveCli(fake)
    one = onenote.file(client, tmp_path, [onenote.entry("kuhyx/alpha", "Fix alpha", ticket(RED))], create)
    assert one is not None
    (tmp_path / onenote.AUTO.file).unlink()  # the listing finds it by its `# ` title too
    assert onenote.file(client, tmp_path, [onenote.entry("kuhyx/b", "Fix b", ticket(RED2))], create) == one
    assert len(create.made) == 1


def test_t2623_a_note_that_never_reads_back_still_keeps_its_id(
    fake: FakeTodoMcp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(onenote, "READ_BACK", (None,))
    client, create = TodoClient(fake.url, fake.token), LiveCli(fake)
    with pytest.raises(TodoError):
        onenote.file(client, tmp_path, [onenote.entry("kuhyx/alpha", "Fix alpha", ticket(RED))], create)
    onenote.file(client, tmp_path, [onenote.entry("kuhyx/b", "Fix b", ticket(RED2))], create)
    assert len(create.made) == 1


def test_t2623_a_card_the_todo_app_cannot_read_never_stops_the_others(
    fake: FakeTodoMcp, tmp_path: Path
) -> None:
    client, create = TodoClient(fake.url, fake.token), Creator(fake)
    old = f"Umbrella: per-repo\n- [ ] kuhyx/alpha (aaaa1111)\n## kuhyx/alpha (aaaa1111)\n{ticket(RED)}"
    umb = fake.seed(None, "Fix nolimit.red in alpha", old)
    gone = Card("deadbeef-0", "todo", old, None, ItemRef("deadbeef"))
    card = Card(f"{umb[:8]}-0", "todo", old, None, ItemRef(umb[:8]))
    assert onenote.fold(tmp_path, [as_card(gone), as_card(card)], client, onenote.Ports(create=create)) == 1
    assert fake.store.notes[umb].status == "done"
