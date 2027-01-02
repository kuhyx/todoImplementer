"""`python -m todoimpl.errors.close`: a terminal session closes its own finished tickets (no Ship since a4dee20)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from todoimpl.errors import close, ledger
from todoimpl.repotask.ids import repo_card_id
from todoimpl.runner import dartside
from todoimpl.term import driver
from todoimpl.term import parts as term_parts
from todoimpl.todo_mcp.client import TodoClient
from todoimpl.todo_mcp.items import Item, split_items
from todoimpl.todo_mcp.model import TodoError
from todoimpl.umbrella import note

if TYPE_CHECKING:
    from fake_todo_mcp import FakeTodoMcp
    from todoimpl.repotask.model import Part

BODY = """Automatic tasks
Umbrella: per-repo
- [ ] kuhyx/alpha (aaaa1111)
- [ ] kuhyx/beta (bbbb2222)
- [ ] kuhyx/gamma (cccc3333)
- [-] kuhyx/delta (dddd4444)
## kuhyx/alpha (aaaa1111)
Fix alpha
Error-Signature: alpha:sig1
## kuhyx/beta (bbbb2222)
Fix beta
Error-Signature: beta:sig2
## kuhyx/gamma (cccc3333)
kuhy's own words
## kuhyx/delta (dddd4444)
Fix delta
Error-Signature: delta:sig4
"""
HEAD = "f" * 40


def _client(fake: FakeTodoMcp) -> TodoClient:
    return TodoClient(fake.url, fake.token)


def _umbrella(fake: FakeTodoMcp, root: Path) -> str:
    for key, repo in (("alpha:sig1", "kuhyx/alpha"), ("beta:sig2", "kuhyx/beta"), ("delta:sig4", "kuhyx/delta")):
        ledger.put(root, key, state="ticket", repo=repo, title=key)
    return fake.seed(None, "Automatic tasks", BODY)[:8]


def _marks(fake: FakeTodoMcp, note8: str) -> list[str]:
    return [mark for _repo, _key, mark in note.boxes(_client(fake).get_task(note8).body)]


def _states(root: Path) -> dict[str, str]:
    return {key: entry["state"] for key, entry in ledger.load(root).items()}


def test_umbrella_children_tick_by_label_or_run_id_and_their_errors_ship(fake: FakeTodoMcp, tmp_path: Path) -> None:
    note8 = _umbrella(fake, tmp_path)
    lines = close.close(
        _client(fake), tmp_path, f"{note8}-0", ["aaaa1111-0", f"{note8}-2"], now=3.0, head=lambda _r: HEAD
    )
    assert _marks(fake, note8) == ["x", "x", " ", "-"]
    assert _client(fake).get_task(note8).status != "done"  # kuhy's Done closes the note; the session lives on
    assert _states(tmp_path) == {"alpha:sig1": "shipped", "beta:sig2": "shipped", "delta:sig4": "ticket"}
    assert ledger.load(tmp_path)["alpha:sig1"]["commit"] == HEAD
    assert "ticked: aaaa1111-0" in lines
    assert "ticked: bbbb2222-0" in lines


def test_a_bare_id8_names_the_first_box_and_a_rerun_still_marks(fake: FakeTodoMcp, tmp_path: Path) -> None:
    note8 = _umbrella(fake, tmp_path)
    _client(fake).tick_child(note8, "aaaa1111-0")  # ticked earlier, its error never marked
    lines = close.close(_client(fake), tmp_path, f"{note8}-0", ["aaaa1111"], head=lambda _r: HEAD)
    assert lines[0] == "already closed: aaaa1111"
    assert _states(tmp_path)["alpha:sig1"] == "shipped"


@pytest.mark.parametrize(
    ("names", "why"),
    [
        (["aaaa1111-0", "cccc3333-0"], "kuhy's own work"),
        (["aaaa1111-0", "dddd4444-0"], "dropped"),
        (["aaaa1111-0", "eeee5555-0"], "no umbrella child or part"),
        (["aaaa1111-0", "NOTE-9"], "is an umbrella"),
    ],
)
def test_nothing_is_written_when_one_name_cannot_close(
    fake: FakeTodoMcp, tmp_path: Path, names: list[str], why: str
) -> None:
    note8 = _umbrella(fake, tmp_path)
    names = [name.replace("NOTE", note8) for name in names]
    with pytest.raises(close.CloseError, match=why):
        close.close(_client(fake), tmp_path, f"{note8}-0", names, head=lambda _r: HEAD)
    assert _marks(fake, note8) == [" ", " ", " ", "-"]
    assert _states(tmp_path)["alpha:sig1"] == "ticket"


def test_a_repo_cards_ticket_part_closes_its_section(fake: FakeTodoMcp, tmp_path: Path) -> None:
    ledger.put(tmp_path, "demo:a1", state="ticket", repo="kuhyx/demo", title="a")
    note_id = fake.seed_sections("kuhyx/demo", [("Fix a", "Error-Signature: demo:a1"), ("Mine", "do x")])
    note8, card = note_id[:8], repo_card_id("kuhyx/demo")
    with pytest.raises(close.CloseError, match="kuhy's own work"):
        close.close(_client(fake), tmp_path, card, [f"{note8}-1"], head=lambda _r: HEAD)
    with pytest.raises(close.CloseError, match="not a part of card"):
        close.close(_client(fake), tmp_path, "0123abcd-0", [f"{note8}-0"], head=lambda _r: HEAD)
    assert close.close(_client(fake), tmp_path, card, [f"{note8}-0"], head=lambda _r: HEAD)[0] == f"closed: {note8}-0"
    task = _client(fake).get_task(note8)
    assert [item.status for item in split_items(task)] == ["done", "todo"]
    assert _states(tmp_path) == {"demo:a1": "shipped"}


def test_main_prints_what_it_did_or_why_not(
    fake: FakeTodoMcp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    note8 = _umbrella(fake, tmp_path)
    monkeypatch.setattr(TodoClient, "from_env", classmethod(lambda _cls: _client(fake)))
    monkeypatch.setattr(close.shipmark, "origin_head", lambda _repo: HEAD)
    assert close.main(["--root", str(tmp_path), f"{note8}-0", "cccc3333-0"]) == 1
    assert "kuhy's own work" in capsys.readouterr().err
    assert close.main(["--root", str(tmp_path), f"{note8}-0", "bbbb2222-0"]) == 0
    assert "beta:sig2: shipped at ffffffffffff" in capsys.readouterr().out


def test_an_app_that_gives_no_answer_is_not_a_wrong_name(fake: FakeTodoMcp, tmp_path: Path) -> None:
    note8 = _umbrella(fake, tmp_path)
    fake.fail_next(401)
    with pytest.raises(TodoError, match="token rejected"):
        close.close(_client(fake), tmp_path, f"{note8}-0", ["aaaa1111"], head=lambda _r: HEAD)


def test_the_command_is_the_dart_program_when_it_is_built(tmp_path: Path) -> None:
    program = Path.home() / dartside.BUILT / "board/bundle/bin/close_tickets"
    program.parent.mkdir(parents=True)
    program.touch()
    assert close.command("abcd1234-0", tmp_path) == f"{program} --root {tmp_path} abcd1234-0"


def _item(body: str, parts: tuple[Part, ...] = ()) -> Item:
    return Item("abcd1234", 0, "Tickets", body, None, "todo", None, parts=parts)


def test_a_ticket_cards_prompt_names_the_close_command(tmp_path: Path) -> None:
    run_dir = tmp_path / "run" / "abcd1234-0"
    run_dir.mkdir(parents=True)
    line = close.command("abcd1234-0", tmp_path / "run")
    assert line.endswith(f"-m todoimpl.errors.close --root {tmp_path / 'run'} abcd1234-0")
    assert line in driver.system(_item(BODY), run_dir)
    assert line not in driver.prompt(_item(BODY))
    assert line not in driver.system(_item("kuhy's own note"), run_dir)
    assert "Closing finished tickets" not in driver.system(_item("kuhy's own note"), run_dir)


def test_new_ticket_parts_bring_the_close_command(tmp_path: Path) -> None:
    from todoimpl.repotask.model import Part  # noqa: PLC0415

    def part(body: str) -> Part:
        return Part("abcd1234-1", "abcd1234", 1, "t", body, "low", None, human=False, held=False)

    run_dir = tmp_path / "1234abcd-0"
    assert close.command("1234abcd-0", tmp_path) in term_parts.text([part("Error-Signature: a:b")], run_dir)
    assert "Closing finished tickets" not in term_parts.text([part("mine")], run_dir)
