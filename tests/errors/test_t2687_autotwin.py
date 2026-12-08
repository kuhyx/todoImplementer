"""T2687: one issue, one child of the automatic note (`errors/autotwin.py`).

The automatic note keeps a child short (title and identity lines), its whole ticket in the run root, so a twin
signature (kartka signs its slow waits per route) is matched on that whole text's `Error:` line.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from errfakes import rec
from test_t2623_one_nolimit_note import Creator
from todoimpl.errors import autotwin, onenote, ticket
from todoimpl.errors.marks import signatures
from todoimpl.errors.record import AppError, parse
from todoimpl.todo_mcp.client import TodoClient
from todoimpl.umbrella import note

if TYPE_CHECKING:
    from pathlib import Path

    from fake_todo_mcp import FakeTodoMcp

REPO = "kuhyx/kartka"


def record(signature: str, **over: object) -> AppError:
    found = parse(rec(signature=signature, **over))
    assert found is not None
    return found


def _entry(found: AppError) -> onenote.Entry:
    return onenote.entry(found.repo, ticket.title(found), ticket.body(found))


def test_t2687_join_finds_the_twin_on_its_whole_text(fake: FakeTodoMcp, tmp_path: Path) -> None:
    client = TodoClient(fake.url, fake.token)
    first, second = record("aaaa000001"), record("bbbb000002")
    one = onenote.file(client, tmp_path, [_entry(first)], Creator(fake))
    assert one is not None
    (kid,) = note.children(client.get_task(one).body)
    assert "Error: " not in kid.text  # the note keeps it short: the issue is read from the run root
    title = autotwin.join(client, tmp_path, second, ticket.body(second))
    assert title == kid.title
    (kid,) = note.children(client.get_task(one).body)
    assert set(signatures(kid.text)) == {first.key, second.key}
    label = onenote.Entry(REPO, (first.key,), "").label
    whole = onenote.full_text(tmp_path, label, "")
    assert whole.count("Error-Signature: ") == 2  # the twin's block joined the saved text
    assert autotwin.join(client, tmp_path, second, ticket.body(second)) == kid.title  # held: nothing added
    assert len(signatures(note.children(client.get_task(one).body)[0].text)) == 2


def test_t2687_join_skips_another_issue_a_done_child_and_no_note(fake: FakeTodoMcp, tmp_path: Path) -> None:
    client = TodoClient(fake.url, fake.token)
    first = record("aaaa000001")
    assert autotwin.join(client, tmp_path, first, ticket.body(first)) is None  # no automatic note yet
    one = onenote.file(client, tmp_path, [_entry(first)], Creator(fake))
    assert one is not None
    other = record("cccc000003", message="TimeoutException: the server did not answer")
    assert autotwin.join(client, tmp_path, other, ticket.body(other)) is None
    client.tick_child(one, note.children(client.get_task(one).body)[0].label)
    twin = record("bbbb000002")
    assert autotwin.join(client, tmp_path, twin, ticket.body(twin)) is None  # done: a new child is filed


def test_t2687_same_tick_twins_become_one_entry() -> None:
    a, b = record("aaaa000001"), record("bbbb000002")
    c = record("cccc000003", message="TimeoutException: the server did not answer")
    entries = [(r.app, _entry(r)) for r in (a, b, c)]
    groups = autotwin.group(entries)
    assert groups == [[0, 1], [2]]
    merged = autotwin.merged([entries[n][1] for n in groups[0]])
    assert merged.keys == (a.key, b.key)
    assert merged.label == entries[0][1].label  # the first signature names the child
    assert set(signatures(merged.text)) == {a.key, b.key}
