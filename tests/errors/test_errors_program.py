"""The errors loop leaves the tickets to the Dart program and starts the cards itself."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import TYPE_CHECKING

from errfakes import kartka_entry
from todoimpl import notesize
from todoimpl.errors import ledger, program
from todoimpl.runner import dartside

if TYPE_CHECKING:
    import pytest
    from loopfakes import World


def fake(body: str) -> Path:
    path = Path.home() / dartside.BUILT / "board/bundle/bin/errors_tick"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_the_program_files_and_the_server_starts(world: World) -> None:
    world.entries(kartka_entry())
    side = Path.home() / dartside.PYTHON_SIDE
    side.parent.mkdir(parents=True, exist_ok=True)
    side.touch()
    fake("exit 3")
    world.tick()  # the way back: Python files the ticket
    assert len(world.made) == 1
    assert world.ledger()
    side.unlink()
    world.rig.root.joinpath(ledger.FILE).unlink()
    fake('echo run >>"$TODOIMPL_HOME/seen"')
    world.tick()
    assert (world.rig.root / "seen").read_text(encoding="utf-8") == "run\n"
    assert world.ledger() == {}  # Python tracked nothing


def test_a_failed_program_is_said_and_files_nothing(world: World, caplog: pytest.LogCaptureFixture) -> None:
    world.entries(kartka_entry())
    fake("exit 1")
    with caplog.at_level(logging.WARNING):
        world.tick()
    assert "errors_tick ended with 1" in caplog.text
    assert not world.made
    assert not program.run(fake("sleep 5"), world.rig.root, limit=0.05)


def test_two_writers_of_the_ledger_lose_nothing(tmp_path: Path) -> None:
    def write(name: str) -> None:
        for n in range(20):
            ledger.put(tmp_path, f"{name}:{n}", state="ticket")

    threads = [threading.Thread(target=write, args=(name,)) for name in "abc"]
    for one in threads:
        one.start()
    for one in threads:
        one.join()
    assert len(ledger.load(tmp_path)) == 60


def test_a_note_is_counted_as_the_todo_app_counts_it() -> None:
    body = "x" * (notesize.MAX_BYTES - len("# title\n\n"))
    assert notesize.fits_note("title", body)
    assert not notesize.fits_note("title", body + "x")
