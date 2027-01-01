"""The step line of a running card (d169c86d-0): the plan's step, else the last action, read on as it grows."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from todoimpl.term import step

if TYPE_CHECKING:
    from pathlib import Path


def _says(*blocks: dict[str, Any]) -> dict[str, Any]:
    return {"type": "assistant", "message": {"content": list(blocks)}}


def _text(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def _call(name: str, **data: str) -> dict[str, Any]:
    return {"type": "tool_use", "name": name, "input": data}


def _add(path: Path, *records: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as out:
        out.writelines(json.dumps(r, separators=(",", ":")) + "\n" for r in records)


def test_the_plan_wins_over_the_last_action_until_his_next_prompt(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    path.touch()
    assert step.of(str(path)) is None
    _add(path, _says(_call("Bash", command="ls", description="List files")))
    assert step.of(str(path)) == {"text": "List files"}
    _add(path, _says(_text("All clear.\n\n**Step 3/7: running tests**"), _call("Read", file_path="/a/b.py")))
    assert step.of(str(path)) == {"n": 3, "of": 7, "text": "running tests"}
    _add(path, {"type": "user", "message": {"content": "(board) The PC restarted while you were working"}})
    assert step.of(str(path)) == {"n": 3, "of": 7, "text": "running tests"}
    _add(path, {"type": "user", "message": {"content": "now do this too"}})
    assert step.of(str(path)) == {"text": "Reading b.py"}


def test_a_half_written_line_waits_and_a_rewritten_file_starts_over(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    line = json.dumps(_says(_text("Step 1/2: read the code")), separators=(",", ":"))
    path.write_text(line[:60], encoding="utf-8")
    assert step.of(str(path)) is None
    path.write_text(line + "\n", encoding="utf-8")
    assert step.of(str(path)) == {"n": 1, "of": 2, "text": "read the code"}
    path.write_text("{}\n", encoding="utf-8")
    assert step.of(str(path)) is None


def test_a_command_with_no_description_shows_without_its_folder() -> None:
    assert step.label("Bash", {"command": "cd /home/kuhy/a/b && git status"}) == "git status"
