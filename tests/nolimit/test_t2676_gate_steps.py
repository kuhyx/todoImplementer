"""T2676: a repo's `gate-steps` bullet splits the no-limit gate into steps, each under the 60 s cut.

Live: todoImplementer's gate `make fast` ran as one 60 s step and was cut whenever a change reached many
tests (perf.slowstep, slow-nolimit-gate, 4x from 2026-11-28); a0aa663f-4's free session then split
`make a b` targets, which `make fast` never has, and broke test_t2588.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from nolimitfakes import kuhy_repo, remote_log
from todoimpl.errors.sources import state_base
from todoimpl.nolimit import bump, fixes, repos, run, status

if TYPE_CHECKING:
    from runnerfakes import Env

NOW = 1_800_000_000.0
ROOT = Path(__file__).resolve().parents[2]


def _signatures() -> list[object]:
    path = state_base() / "app-errors" / "nolimit.json"
    rows = json.loads(path.read_text(encoding="utf-8"))["errors"] if path.exists() else []
    return [r["signature"] for r in rows if r.get("open", True)]


def _repo(
    world: Env, monkeypatch: pytest.MonkeyPatch, lister: str, files: dict[str, str] | None = None
) -> repos.Repo:
    monkeypatch.setattr(fixes, "autofix", lambda _wt: [])
    monkeypatch.setattr(fixes, "setup", lambda _wt: [])
    kuhy_repo(world, files=files, gate="false", gate_steps=lister)
    found = repos.load(world.src / "demo")
    assert found is not None
    return found


def _lister(log: Path, *commands: str) -> str:
    return "printf '%s\\n' " + " ".join(f"'echo {c} >> {log} && {c}'" for c in commands)


def test_t2676_each_listed_command_runs_as_its_own_step_instead_of_the_gate(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = world.tmp / "steps.log"
    repo = _repo(world, monkeypatch, _lister(log, "true", "true", "true"))
    assert run.visit(repo, NOW) == status.GREEN  # `gate: false` never ran
    assert log.read_text(encoding="utf-8").split() == ["true", "true", "true"]
    assert _signatures() == []


def test_t2676_a_red_step_ends_the_gate_and_files_its_failure(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = world.tmp / "steps.log"
    repo = _repo(world, monkeypatch, _lister(log, "true", "false", "true"))
    assert run.visit(repo, NOW) == status.RED
    assert log.read_text(encoding="utf-8").split() == ["true", "false"]
    assert [str(s).startswith("nolimit-gate") for s in _signatures()] == [True]


def test_t2676_a_lister_that_prints_nothing_is_red(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    assert run.visit(_repo(world, monkeypatch, "true"), NOW) == status.RED
    assert _signatures() == ["nolimit-gate-steps"]


def test_t2676_a_red_lister_is_red(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    assert run.visit(_repo(world, monkeypatch, "echo true; exit 3"), NOW) == status.RED
    assert _signatures() == ["nolimit-gate-steps"]


def test_t2676_a_green_bump_runs_the_listed_steps_once(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    script = world.home / bump.SCRIPT
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("import pathlib\npathlib.Path('deps.txt').write_text('lib==2\\n')\n", encoding="utf-8")
    log = world.tmp / "steps.log"
    files = {"scripts/check_dependency_freshness.sh": "exit 0\n", "deps.txt": "lib==1\n"}
    repo = _repo(world, monkeypatch, _lister(log, "true", "true"), files)
    assert run.visit(repo, NOW) == status.PUSHED
    assert log.read_text(encoding="utf-8").split() == ["true", "true"]
    assert remote_log(world)[0] == "Bump dependency pins to the newest stable"


def test_t2676_this_repo_lists_its_gate_through_its_script() -> None:
    commands = repos.commands_of((ROOT / "CLAUDE.md").read_text(encoding="utf-8"))
    assert commands["gate-steps"] == "scripts/gate_steps.sh"
    assert (ROOT / "scripts" / "gate_steps.sh").stat().st_mode & 0o111
