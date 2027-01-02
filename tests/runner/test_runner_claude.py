import subprocess
from pathlib import Path

import pytest
from runnerfakes import Env, executable
from todoimpl.runner import claude


def test_claude_bin_prefers_env_then_path_then_local_bin(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TODOIMPL_CLAUDE", "/opt/claude")
    assert claude.claude_bin() == "/opt/claude"
    monkeypatch.delenv("TODOIMPL_CLAUDE")
    assert claude.claude_bin() == str(world.bin / "claude")
    monkeypatch.setenv("PATH", "/nonexistent")
    assert claude.claude_bin() == str(world.home / ".local" / "bin" / "claude")


def test_kill_tree_escalates_to_sigkill_and_tolerates_dead_groups(tmp_path: Path) -> None:
    stubborn = tmp_path / "stubborn.sh"
    executable(stubborn, "#!/bin/bash\ntrap '' TERM\necho ready\nsleep 20\n")
    proc = subprocess.Popen([str(stubborn)], stdout=subprocess.PIPE, text=True, start_new_session=True)
    assert proc.stdout is not None
    assert proc.stdout.readline() == "ready\n"
    claude.kill_tree(proc, grace=0.2)
    assert proc.returncode == -9
    proc.stdout.close()
    done = subprocess.Popen(["true"], start_new_session=True)
    done.wait()
    claude.kill_tree(done, grace=0.1)
