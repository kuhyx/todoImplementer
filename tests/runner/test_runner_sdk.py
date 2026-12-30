"""A Flutter SDK that a script puts in front of the shims still goes through the build queue (sdk.sh)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock

TOOL = '#!/bin/bash\necho "$0 $1 <$2>"\n'


@pytest.mark.parametrize("shell", ["zsh", "bash"])
def test_an_sdk_in_front_of_the_shims_goes_to_the_shim(
    tmp_path: Path, shell: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not shutil.which(shell):
        pytest.skip(f"no {shell}")
    monkeypatch.setattr(buildlock, "root", lambda: tmp_path / "root")
    env_file = buildlock.turn_env("c-0")["CLAUDE_ENV_FILE"]
    shim = tmp_path / "root" / buildlock.SHIM_DIR / "flutter"
    executable(shim, TOOL)  # in a git hook the real one takes no slot (buildlock.sh in_gate)
    sdk, stub = tmp_path / "fvm" / "versions" / "3" / "bin", tmp_path / "stub"
    (sdk / "cache" / "dart-sdk").mkdir(parents=True)
    stub.mkdir()
    executable(sdk / "flutter", TOOL)
    executable(stub / "flutter", TOOL)
    call = 'export PATH="$1:$PATH"; flutter test "a b"'
    executable(tmp_path / "lane.sh", f"#!/bin/bash\n# fvm/versions\nset -euo pipefail\n{call}\n")
    command = f". {env_file}\n{tmp_path}/lane.sh {sdk}\n{tmp_path}/lane.sh {stub}\nset -- {sdk}\n{call}"
    env = {key: value for key, value in os.environ.items() if key != "BASH_ENV"}
    flags = ["-f"] if shell == "zsh" else ["--norc"]
    done = subprocess.run(
        [shell, *flags, "-c", command], env=env, capture_output=True, text=True, timeout=30, check=False
    )
    ran = [shim, stub / "flutter", shim]
    assert done.stdout.splitlines() == [f"{tool} test <a b>" for tool in ran], done.stderr


def test_a_script_that_names_no_sdk_still_finds_the_path_of_flutter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(buildlock, "root", lambda: tmp_path / "root")
    env_file = buildlock.turn_env("c-0")["CLAUDE_ENV_FILE"]
    executable(tmp_path / "where.sh", "#!/bin/bash\nset -eu\ncommand -v flutter\n")
    command = f". {env_file}\n{tmp_path}/where.sh"
    env = {key: value for key, value in os.environ.items() if key != "BASH_ENV"}
    done = subprocess.run(
        ["bash", "--norc", "-c", command], env=env, capture_output=True, text=True, timeout=30, check=False
    )
    assert done.stdout == f"{tmp_path}/root/{buildlock.SHIM_DIR}/flutter\n", done.stderr
