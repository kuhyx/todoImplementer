"""A repo's `commit-prep` steps run on the staged tree before the runner's autofix and bump commits.

Live: tutor's pre-commit pytest hook refuses a `pyproject.toml` change without a pass stamp for the staged
tree ("no pass stamp", first "`.venv/bin/python` not found"), so every bump commit went red (ticket e3dab91f,
`nolimit-bump-commit`). The fake hook here refuses any tree its prep step did not stamp.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from nolimitfakes import kuhy_repo, remote_log
from todoimpl.errors.sources import state_base
from todoimpl.nolimit import bump, fixes, repos, run, status

if TYPE_CHECKING:
    from runnerfakes import Env

NOW = 1_800_000_000.0
STAMP = 'git write-tree > "$(git rev-parse --git-common-dir)/stamp"\n'
HOOK = '#!/bin/sh\n[ "$(cat "$(git rev-parse --git-common-dir)/stamp" 2>/dev/null)" = "$(git write-tree)" ]\n'


def _signatures(*, filed: bool = False) -> list[object]:
    """Return the open runner tickets; `filed`: all filed, also those a green visit resolved at its end."""
    path = state_base() / "app-errors" / "nolimit.json"
    rows = json.loads(path.read_text(encoding="utf-8"))["errors"] if path.exists() else []
    return [r["signature"] for r in rows if filed or r.get("open", True)]


def _repo(world: Env, monkeypatch: pytest.MonkeyPatch, *, bumps: bool = True, **commands: str) -> repos.Repo:
    monkeypatch.setattr(fixes, "autofix", lambda _wt: [])
    monkeypatch.setattr(fixes, "setup", lambda _wt: [])
    if bumps:
        script = world.home / bump.SCRIPT
        script.parent.mkdir(parents=True, exist_ok=True)
        bumper = "import pathlib\npathlib.Path('deps.txt').write_text('lib==2\\n')\n"
        script.write_text(bumper, encoding="utf-8")
    files = {"scripts/check_dependency_freshness.sh": "exit 0\n", "deps.txt": "lib==1\n", "stamp.sh": STAMP}
    path = kuhy_repo(world, files=files, gate="true", **commands)
    hook = path / ".git" / "hooks" / "pre-commit"
    hook.write_text(HOOK, encoding="utf-8")
    hook.chmod(0o755)
    found = repos.load(path)
    assert found is not None
    return found


def test_the_bump_commits_once_its_prep_stamped_the_staged_tree(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(world, monkeypatch, commit_prep="echo 'sh stamp.sh'")
    assert run.visit(repo, NOW) == status.PUSHED
    assert remote_log(world)[0] == "Bump dependency pins to the newest stable"
    assert _signatures() == []


def test_without_prep_the_stamp_hook_refuses_the_bump_commit(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run.visit(_repo(world, monkeypatch), NOW) == status.GREEN  # bump dropped, base green
    assert remote_log(world)[0] != "Bump dependency pins to the newest stable"
    assert _signatures(filed=True) == ["nolimit-bump-commit"]


def test_a_red_prep_step_drops_the_bump_and_files_it(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _repo(world, monkeypatch, commit_prep="printf '%s\\n' 'sh stamp.sh' false")
    assert run.visit(repo, NOW) == status.GREEN
    assert remote_log(world)[0] != "Bump dependency pins to the newest stable"
    assert _signatures(filed=True) == ["nolimit-commit-prep"]


def test_a_lister_that_prints_nothing_commits_as_is(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _repo(world, monkeypatch, bumps=False, commit_prep="true")
    monkeypatch.setattr(fixes, "autofix", lambda _wt: [("fix", "echo x >> deps.txt")])
    assert run.visit(repo, NOW) == status.RED  # nothing stamped: the hook refuses the autofix commit
    assert "nolimit-commit" in _signatures()


def test_the_autofix_commit_runs_the_prep_too(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _repo(world, monkeypatch, bumps=False, commit_prep="echo 'sh stamp.sh'")
    monkeypatch.setattr(fixes, "autofix", lambda _wt: [("fix", "echo x >> deps.txt")])
    assert run.visit(repo, NOW) == status.PUSHED
    assert remote_log(world)[0] == "Apply lint and format autofixes"


def test_eac2e13d_a_queue_note_of_the_lister_is_no_prep_step(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    # live 2027-01-01: tutor's lister waited for a build slot, and "waiting for build lock held by 656f0d08-0
    # (dart test) since ..." ran as its first step: "syntax error near unexpected token `('"
    note = "echo 'waiting for build lock held by x (dart test)' >&2"
    repo = _repo(world, monkeypatch, commit_prep=f"{note}; echo 'sh stamp.sh'")
    assert run.visit(repo, NOW) == status.PUSHED
    assert _signatures(filed=True) == []
