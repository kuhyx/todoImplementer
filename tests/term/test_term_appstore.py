"""The app store paragraph of a card's first prompt (term/appstore.py; kuhy, 2026-12-16, part 91056a87-0)."""

from __future__ import annotations

from pathlib import Path

import pytest
from todoimpl.term import appstore, driver, step


def _app(root: Path, package: str = "com.kuhy.demo", gradle: str = "build.gradle.kts") -> Path:
    (root / "android/app").mkdir(parents=True)
    (root / "pubspec.yaml").write_text("name: demo\n", encoding="utf-8")
    (root / "android/app" / gradle).write_text(f'android {{\n    applicationId = "{package}"\n}}\n', encoding="utf-8")
    return root


@pytest.fixture
def script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "store.sh"
    path.write_text("#!/bin/bash\n", encoding="utf-8")
    monkeypatch.setenv("APP_STORE_SCRIPT", str(path))
    return path


@pytest.mark.parametrize("where", ["", "app", "mobile", "client/app"])
def test_the_app_is_found_where_store_sh_finds_it(tmp_path: Path, script: Path, where: str) -> None:
    repo = tmp_path / "repo"
    app = _app(repo / where if where else repo)
    text = appstore.hint(repo)
    assert text is not None
    assert f"{script} release {app} --detach" in text
    assert "com.kuhy.demo" in text
    assert "never tell him to install" in text  # his phone does it, or the session (kuhy, 2026-12-29)
    assert f"{script} install com.kuhy.demo\n" in text


def test_groovy_gradle_and_kuhys_other_prefixes(tmp_path: Path, script: Path) -> None:
    assert appstore.hint(_app(tmp_path / "a", "dev.kuhy.x", "build.gradle"))
    assert appstore.hint(_app(tmp_path / "b", "com.kadonoakari.game"))


def test_no_paragraph_without_an_app_the_shelf_takes(tmp_path: Path, script: Path) -> None:
    assert appstore.hint(tmp_path / "missing") is None
    (tmp_path / "web").mkdir()
    (tmp_path / "web/pubspec.yaml").write_text("name: web\n", encoding="utf-8")
    assert appstore.hint(tmp_path) is None  # Flutter without android/
    assert appstore.hint(_app(tmp_path / "other", "org.example.app")) is None
    no_id = _app(tmp_path / "noid")
    (no_id / "android/app/build.gradle.kts").write_text("android {}\n", encoding="utf-8")
    assert appstore.hint(no_id) is None


def test_no_paragraph_without_the_store_checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_STORE_SCRIPT", str(tmp_path / "absent/store.sh"))
    assert appstore.hint(_app(tmp_path / "repo")) is None


def test_the_paragraph_goes_to_the_system_prompt_not_his_prompt(tmp_path: Path, script: Path) -> None:
    """kuhy (2026-12-20): the board's own lines must not show up as if he typed them."""

    class Item:
        title, body, parts = "Fix the app", "The button is wrong", []

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "attachments" / "old-part").mkdir(parents=True)
    (run_dir / "attachments" / "old-part" / "1.png").write_bytes(b"png")
    worktree = _app(tmp_path / "wt")
    assert driver.prompt(Item()) == "Fix the app\n\nThe button is wrong"  # type: ignore[arg-type]
    assert driver.system(Item(), run_dir, worktree).startswith("kuhy's app store:")  # type: ignore[arg-type]
    assert driver.system(Item(), run_dir, run_dir) == step.TOLD  # type: ignore[arg-type]
