"""T2651: `python -m todoimpl.errors.regoal` rewrites the old goal line of open tickets, dry run first."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fake_todo_mcp import FakeTodoMcp
from todoimpl.board.state import RunState, load, save
from todoimpl.errors import regoal, ticket
from todoimpl.todo_mcp.client import TodoClient

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

OLD = f"""{ticket.OLD_GOAL}
{ticket.DONE}

Error: nolimit.red: the no-limit runner found 'make test' red (gate): make it green
Detail: exit 2: missing: run ./install.sh
Error-Signature: r:nolimit-gate"""


def _seed(fake: FakeTodoMcp, root: Path) -> str:
    note = fake.seed("kuhyx/r", "r todos", OLD, id="aaaa1111-0000")
    fake.seed("kuhyx/r", "other", "plain kuhy text", id="bbbb2222-0000")
    child = root / "cccc3333-0" / "children" / "cccc3333-1"
    child.mkdir(parents=True)
    failed = RunState(task_id="cccc3333-1", stage="failed", repo="kuhyx/r", note_body=OLD)
    failed.sessions["live_check"] = {"session_id": "s-old", "calls": 14}
    save(child, failed)
    (child / "task.md").write_text(f"{OLD}\n\nWork only in this checkout.\n", encoding="utf-8")
    (child / "plan.md").write_text(f"## Approach\n{OLD}\n\n## Acceptance criteria\nC1. x\n", encoding="utf-8")
    live = root / "dddd4444-0"
    live.mkdir()
    save(live, RunState(task_id="dddd4444-0", stage="implement", repo="kuhyx/r", note_body=OLD))
    return note


def test_t2651_a_dry_run_names_the_notes_and_runs_and_writes_nothing(
    fake: FakeTodoMcp, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    note = _seed(fake, tmp_path)
    assert regoal.main(["--root", str(tmp_path)], TodoClient(fake.url, fake.token)) == 0
    out = capsys.readouterr().out
    assert f"would rewrite 1 note(s): {note[:8]}" in out
    assert "would rewrite 1 run(s): cccc3333-1" in out
    assert OLD in fake.store.notes[note].text
    assert not [name for name, _ in fake.calls if name == "update_task"]


def test_t2651_apply_rewrites_the_note_and_the_runs_copy(fake: FakeTodoMcp, tmp_path: Path) -> None:
    note = _seed(fake, tmp_path)
    assert regoal.main(["--root", str(tmp_path), "--apply"], TodoClient(fake.url, fake.token)) == 0
    text = fake.store.notes[note].text
    assert ticket.OLD_GOAL not in text
    assert "Proof: in a fresh clone of the repo, `make test` exits 0" in text
    assert ticket.FRESH_HINT in text
    st = load(tmp_path / "cccc3333-0" / "children" / "cccc3333-1")
    assert st is not None
    assert st.note_body is not None
    assert ticket.SCOPE in st.note_body
    assert st.sessions == {}  # its next turn reads the new goal in a fresh session
    for name in ("task.md", "plan.md"):
        text = (tmp_path / "cccc3333-0" / "children" / "cccc3333-1" / name).read_text(encoding="utf-8")
        assert ticket.OLD_GOAL not in text
        assert ticket.GOAL in text
    busy = load(tmp_path / "dddd4444-0")
    assert busy is not None
    assert busy.note_body == OLD  # the server writes a live run itself
