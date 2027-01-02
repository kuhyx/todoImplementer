"""scripts/token_ingest.sh: the Dart program when it is built, else the Python one."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _say(path: Path, word: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'#!/bin/bash\necho "{word} $*"\nexit 75\n', encoding="utf-8")
    path.chmod(0o755)


def _run(tmp_path: Path) -> tuple[str, int]:
    _say(tmp_path / "bin" / "uv", "python")
    env = {"HOME": str(tmp_path), "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}"}
    done = subprocess.run(
        [str(REPO / "scripts" / "token_ingest.sh"), "--budget", "45"],
        env=env, capture_output=True, text=True, check=False,
    )
    return done.stdout, done.returncode


def test_python_runs_until_the_program_is_built_and_when_asked(tmp_path: Path) -> None:
    said, code = _run(tmp_path)
    assert said.startswith("python run ")
    assert said.endswith("todoimpl.tokens.ingest --budget 45\n")
    assert code == 75
    program = tmp_path / ".local/lib/todoimplementer/token_store/bundle/bin/token_ingest"
    _say(program, "dart")
    assert _run(tmp_path) == (f"dart --prices {REPO}/server/todoimpl/tokens/prices.json --budget 45\n", 75)
    side = tmp_path / ".config/todoimplementer/python_side"
    side.parent.mkdir(parents=True)
    side.touch()
    assert _run(tmp_path)[0].startswith("python run ")
