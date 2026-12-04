"""T2647: a one-note at the 15 KB cap is marked full and drains; new tickets go on a fresh one."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl import notesize
from todoimpl.errors import onenote
from todoimpl.runner import freeok
from todoimpl.todo_mcp.client import TodoClient
from todoimpl.umbrella import note

if TYPE_CHECKING:
    from pathlib import Path

    from fake_todo_mcp import FakeTodoMcp


@pytest.fixture(autouse=True)
def _public(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(freeok, "public", lambda _repo: True)


def red(n: int) -> onenote.Entry:
    body = f"Error: nolimit.red: red {n}\n" + "x" * 1000 + f"\nError-Signature: alpha:nolimit-{n:010d}"
    return onenote.entry("kuhyx/alpha", f"Fix alpha {n}", body)


def test_t2647_a_full_one_note_drains_and_a_new_one_takes_the_rest(fake: FakeTodoMcp, tmp_path: Path) -> None:
    client, made = TodoClient(fake.url, fake.token), []

    def create(text: str) -> str:
        head, _, body = text.partition("\n")
        made.append(fake.seed(None, head.removeprefix("# "), body))
        return made[-1]

    first = onenote.file(client, tmp_path, [red(n) for n in range(10)], create)
    assert first is not None and notesize.fits(client.get_task(first).body)
    second = onenote.file(client, tmp_path, [red(n) for n in range(5, 20)], create)  # 5..9 already held
    old, new = client.get_task(first).body, client.get_task(second or "").body
    assert second != first and len(made) == 2
    assert onenote.is_full(old) and onenote.is_one(old) and not onenote.is_full(new)
    assert len(note.children(old)) + len(note.children(new)) == 20  # the old one filled up, nothing twice
    assert notesize.fits(old) and notesize.fits(new)
    assert onenote.find(client, tmp_path).id == second  # type: ignore[union-attr]
    assert onenote.mark_full(old) == old


def test_t2647_a_big_batch_is_split_over_notes_each_within_the_cap(fake: FakeTodoMcp, tmp_path: Path) -> None:
    client = TodoClient(fake.url, fake.token)

    def create(text: str) -> str:
        head, _, body = text.partition("\n")
        return fake.seed(None, head.removeprefix("# "), body)

    notes = onenote.file_all(client, tmp_path, [red(n) for n in range(30)], create)
    bodies = [client.get_task(one).body for one in notes]
    assert len(notes) >= 3 and all(notesize.fits(body) for body in bodies)
    assert [onenote.is_full(body) for body in bodies] == [True] * (len(notes) - 1) + [False]
    assert sum(len(note.children(body)) for body in bodies) == 30
