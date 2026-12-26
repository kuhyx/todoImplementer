"""Setup and autofix steps come from the repo's own lockfiles and config."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from todoimpl.nolimit import fixes


def write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        (root / rel).write_text(text, encoding="utf-8")
    return root


def test_nothing_configured_means_no_steps(tmp_path: Path) -> None:
    assert fixes.setup(tmp_path) == []
    assert fixes.autofix(tmp_path) == []


def test_a_uv_repo_with_ruff(tmp_path: Path) -> None:
    write(tmp_path, {"uv.lock": "", "pyproject.toml": "[tool.ruff]\nline-length = 110\n"})
    assert fixes.setup(tmp_path) == [("setup-uv", fixes.UV_SETUP)]
    [(name, command)] = fixes.autofix(tmp_path)
    assert name == "fix-ruff"
    assert command.startswith("uv run --frozen ruff check --fix-only")


def test_6e339f13_an_npm_repo_gets_its_locked_deps_too(tmp_path: Path) -> None:
    """margin-call's `npm run test` ended 127 in the night run: `vitest` was never installed there."""
    write(tmp_path, {"package-lock.json": "{}", "package.json": '{"scripts": {"test": "vitest run"}}'})
    assert fixes.setup(tmp_path) == [("setup-npm", fixes.NPM_SETUP)]
    assert fixes.NPM_SETUP.startswith("npm ci ")  # the lockfile's versions, and package-lock.json stays as is


def test_571a2854_a_lockfile_the_repo_gitignores_is_not_installed(tmp_path: Path) -> None:
    """draft-studio's gate left an ignored `flutter/pubspec.lock`; a day later the pins had moved: exit 65."""
    locks = ("app/pubspec.lock", "flutter/pubspec.lock", "new/pubspec.lock", "kept/pubspec.lock", "uv.lock")
    for rel in (*locks, "flutter/.gitignore", "kept/.gitignore"):
        (tmp_path / rel).parent.mkdir(exist_ok=True)
    write(tmp_path, dict.fromkeys(locks, ""))
    write(tmp_path, {"flutter/.gitignore": "pubspec.lock\n", "kept/.gitignore": "pubspec.lock\n"})
    write(tmp_path, {".gitignore": "/uv.lock\n"})
    for args in (["init", "-q"], ["add", "app"], ["add", "-f", "kept/pubspec.lock"]):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)
    assert fixes.setup(tmp_path) == [
        ("setup-pub-app", f"cd app && {fixes.PUB_SETUP}"),
        ("setup-pub-kept", f"cd kept && {fixes.PUB_SETUP}"),  # tracked: the repo wants it, ignored or not
        ("setup-pub-new", f"cd new && {fixes.PUB_SETUP}"),  # untracked but not ignored: a bump just wrote it
    ]


def test_a_ruff_toml_without_uv_and_a_bad_pyproject(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_bytes(b"\xff")
    write(tmp_path, {"ruff.toml": ""})
    [(_, command)] = fixes.autofix(tmp_path)
    assert command.startswith("ruff check")


def test_t2550_eslint_and_prettier_fix_only_what_the_repos_scripts_lint(tmp_path: Path) -> None:
    scripts = {
        "lint": "astro sync && tsc --noEmit && eslint src && astro check",
        "fmt": "prettier --check src",
    }
    package = {"scripts": scripts, "devDependencies": {"eslint": "1", "prettier": "1"}}
    write(tmp_path, {"pnpm-lock.yaml": "", "package.json": json.dumps(package)})
    assert fixes.setup(tmp_path) == [("setup-pnpm", fixes.PNPM_SETUP)]
    assert fixes.autofix(tmp_path) == [
        ("fix-eslint", "pnpm exec eslint --fix --quiet src ; test $? -le 1"),
        ("fix-prettier", "pnpm exec prettier --write --log-level warn src"),
    ]


def test_eslint_named_by_no_script_or_no_lockfile_is_not_run(tmp_path: Path) -> None:
    write(tmp_path, {"package.json": '{"scripts": {"lint": "eslint ."}}'})
    assert fixes.autofix(tmp_path) == []  # no lockfile
    write(tmp_path, {"pnpm-lock.yaml": "", "package.json": '{"devDependencies": {"eslint": "1"}}'})
    assert fixes.autofix(tmp_path) == []  # no script runs it
    write(tmp_path, {"package.json": '{"scripts": {"lint": "tsc && pnpm exec eslint --max-warnings 0 web"}}'})
    assert fixes.autofix(tmp_path) == [
        ("fix-eslint", "pnpm exec eslint --fix --quiet --max-warnings 0 web ; test $? -le 1")
    ]
    for bad in ("[]", "{", '{"scripts": []}', '{"scripts": {"lint": 3, "x": "prettier"}}'):
        write(tmp_path, {"package.json": bad})
        assert fixes.autofix(tmp_path) == []
