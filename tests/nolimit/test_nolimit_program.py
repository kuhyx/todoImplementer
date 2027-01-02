"""The server starts the Dart tick while the trigger holds and closes its stdin when a route opens."""

from __future__ import annotations

from pathlib import Path

import pytest
from nolimitfakes import kuhy_repo, park
from runnerfakes import Env
from todoimpl.nolimit import program, status, tick
from todoimpl.runner import dartside


def fake(body: str) -> Path:
    path = Path.home() / dartside.BUILT / "board/bundle/bin/nolimit_tick"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def down() -> bool:
    return False


def test_the_tick_starts_the_program_when_it_is_built(world: Env) -> None:
    root, seen = world.root, world.root / "seen"
    kuhy_repo(world, test="true")
    path = fake(f'echo "$*" >{seen}')
    assert program.find() == path
    assert tick.tick(root, gateway_up=down) is None  # nothing limits the plan
    assert not seen.exists() and status.view(root)["active"] is False
    park(root, "aaaa1111-0")
    status.finish(root, "demo", status.PUSHED, 1.0)
    assert tick.tick(root, gateway_up=down, push=False) == status.PUSHED  # what the program left in the file
    assert seen.read_text(encoding="utf-8") == "--until-eof --no-push\n"
    assert status.view(root)["active"] is True
    fake("exit 3")
    assert tick.tick(root, gateway_up=down) is None


def test_the_way_back_runs_the_python_tick(world: Env) -> None:
    fake("exit 3")
    side = Path.home() / dartside.PYTHON_SIDE
    side.parent.mkdir(parents=True, exist_ok=True)
    side.touch()
    kuhy_repo(world, test="true")
    park(world.root, "aaaa1111-0")
    assert tick.tick(world.root, gateway_up=down, push=False) == status.GREEN


def test_a_route_that_opens_closes_its_stdin(tmp_path: Path) -> None:
    ended = tmp_path / "ended"
    path = fake(f"cat; echo x >{ended}")  # cat ends when stdin does
    answers = iter([True, False])
    assert program.run(path, lambda: next(answers), ask=0.01) == 0
    assert ended.exists() and next(answers, None) is None


def test_a_failed_question_closes_it_too(tmp_path: Path) -> None:
    ended = tmp_path / "ended"
    path = fake(f"cat; echo x >{ended}")

    def still() -> bool:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        program.run(path, still, ask=0.01)
    assert ended.exists()
