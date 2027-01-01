"""A repo that pins its Flutter in `.fvmrc` gets its pub commands run as `fvm flutter`.

Live (tutor, ticket 93a00220): `cd app && flutter pub get --enforce-lockfile` exited 65: bare `flutter`
(/usr/bin/flutter) is another SDK than the 3.47.9 pinned in `app/.fvmrc`; one `pubspec.lock` cannot fit both.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

from nolimitfakes import commit
from runnerfakes import sh
from todoimpl.nolimit import bump, fixes, steps, worktree

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _tree(root: Path, *files: str) -> Path:
    for rel in files:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("", encoding="utf-8")
    return root


def test_setup_uses_fvm_when_the_dir_pins_its_flutter(tmp_path: Path) -> None:
    _tree(tmp_path, "app/pubspec.lock", "app/.fvmrc")
    assert fixes.setup(tmp_path) == [("setup-pub-app", "cd app && fvm flutter pub get --enforce-lockfile")]


def test_setup_uses_fvm_when_the_repo_root_pins_its_flutter(tmp_path: Path) -> None:
    _tree(tmp_path, "pubspec.lock", ".fvmrc", "uv.lock")
    assert fixes.setup(tmp_path) == [
        ("setup-uv", fixes.UV_SETUP),
        ("setup-pub", "fvm flutter pub get --enforce-lockfile"),
    ]


def test_setup_keeps_bare_flutter_without_fvmrc(tmp_path: Path) -> None:
    _tree(tmp_path, "app/pubspec.lock", "other/.fvmrc")
    assert fixes.setup(tmp_path) == [("setup-pub-app", f"cd app && {fixes.PUB_SETUP}")]


def test_only_flutter_commands_are_wrapped(tmp_path: Path) -> None:
    _tree(tmp_path, ".fvmrc")
    assert fixes.sdk(tmp_path, ".", "uv lock --quiet") == "uv lock --quiet"
    assert fixes.sdk(tmp_path, ".", "flutter pub get") == "fvm flutter pub get"


def test_the_bump_relocks_with_fvm_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _tree(tmp_path, "app/pubspec.lock", "app/.fvmrc")
    sh(tmp_path, "git", "init", "-q")
    commit(tmp_path, "app/pubspec.lock", "old", "base")
    ran: list[str] = []

    def fake(name: str, command: str, _cwd: Path, **_kw: object) -> steps.Step:
        ran.append(command)
        return steps.Step(name, command, 0, "", 0.0)

    monkeypatch.setattr(steps, "run", fake)
    repo = SimpleNamespace(commands={})  # no `commit-prep` bullet
    assert bump._commit(repo, worktree.Tree(tmp_path, "b", "main"), 0.0)  # type: ignore[arg-type]
    assert ran[0] == "cd app && fvm flutter pub get"
    assert ran[1] == "cd app && fvm flutter pub get --enforce-lockfile"
