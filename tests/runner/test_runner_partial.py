"""Every turn streams partial messages, so a long answer writes stream lines as it goes (T2452)."""

from pathlib import Path

from runnerfakes import Env
from todoimpl.runner import claude


def test_t2452_every_turn_streams_partial_messages(world: Env, tmp_path: Path) -> None:
    del world
    argv = claude.build("implement", "go", tmp_path).argv
    assert argv[argv.index("--verbose") + 1] == "--include-partial-messages"

