"""scripts/term_status.sh: the Dart program when it is built, else the Python hook; nothing outside a card."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "term_status.sh"


def _run(home: Path, run_dir: str) -> str:
    env = {"HOME": str(home), "PATH": os.environ["PATH"], "TODOIMPL_RUN_DIR": run_dir}
    event = json.dumps({"hook_event_name": "SessionStart", "session_id": "s"})
    done = subprocess.run([str(SCRIPT)], input=event, env=env, capture_output=True, text=True, check=True)
    return done.stdout


def test_python_runs_until_the_program_is_built_and_when_asked(tmp_path: Path) -> None:
    file = tmp_path / "term.json"
    assert _run(tmp_path, str(tmp_path)) == ""
    assert json.loads(file.read_text(encoding="utf-8"))["session_id"] == "s"
    file.unlink()
    program = tmp_path / ".local/lib/todoimplementer/run_hooks/bundle/bin/run_hook"
    program.parent.mkdir(parents=True)
    program.write_text('#!/bin/bash\necho "dart $*"\n', encoding="utf-8")
    program.chmod(0o755)
    assert _run(tmp_path, str(tmp_path)) == "dart ti_status\n"
    assert _run(tmp_path, "") == ""
    assert not file.exists()
    side = tmp_path / ".config/todoimplementer/python_side"
    side.parent.mkdir(parents=True)
    side.touch()
    assert _run(tmp_path, str(tmp_path)) == ""
    assert file.exists()
