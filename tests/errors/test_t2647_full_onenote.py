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
    """The split (T2647) stays for a split kind such as the old free note; the automatic note never splits."""
    client, made = TodoClient(fake.url, fake.token), []

    def create(text: str) -> str:
        head, _, body = text.partition("\n")
        made.append(fake.seed(None, head.removeprefix("# "), body))
        return made[-1]

    free = onenote.FREE
    first = onenote.file(client, tmp_path, [red(n) for n in range(10)], create, free)
    assert first is not None and notesize.fits(client.get_task(first).body)
    second = onenote.file(client, tmp_path, [red(n) for n in range(5, 20)], create, free)  # 5..9 already held
    old, new = client.get_task(first).body, client.get_task(second or "").body
    assert second != first and len(made) == 2
    assert onenote.is_full(old) and onenote.is_one(old, free) and not onenote.is_full(new)
    assert len(note.children(old)) + len(note.children(new)) == 20  # the old one filled up, nothing twice
    assert notesize.fits(old) and notesize.fits(new)
    assert onenote.find(client, tmp_path, free).id == second  # type: ignore[union-attr]
    assert onenote.mark_full(old) == old


def test_t2687_the_automatic_note_is_never_split_what_does_not_fit_waits(
    fake: FakeTodoMcp, tmp_path: Path
) -> None:
    client, made = TodoClient(fake.url, fake.token), []

    def create(text: str) -> str:
        head, _, body = text.partition("\n")
        made.append(fake.seed(None, head.removeprefix("# "), body))
        return made[-1]

    big = [red(n) for n in range(200)]
    notes = onenote.file_all(client, tmp_path, big, create)
    assert len(notes) == 1 and len(made) == 1  # ONE note, whatever comes (T2687)
    body = client.get_task(notes[0]).body
    kids = note.children(body)
    assert notesize.fits(body) and not onenote.is_full(body)
    assert 30 < len(kids) < 200  # short children: many fit, the rest wait in the ledger for room
    assert all("x" * 100 not in kid.text for kid in kids)  # the note keeps the title and identity lines only
    first = big[0]
    assert onenote.full_text(tmp_path, first.label, "") == first.text  # the whole ticket in the run root
    again = onenote.file_all(client, tmp_path, big, create)
    assert again == notes and len(made) == 1  # still the same note, nothing twice
    after = client.get_task(notes[0]).body
    labels = [kid.label for kid in note.children(after)]
    assert len(labels) == len(set(labels)) and len(labels) - len(kids) <= 1 and notesize.fits(after)
