"""Card 4fe4be84-0: a tag-only push trigger does not take Ship's branch push (signal-bot app-release.yml)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from apkfakes import calls, fakes
from runnerfakes import Env, make_repo, sh
from todoimpl.runner import apkguard, apkhost, apkworkflow
from todoimpl.runner.files import read_json

SIGNAL_BOT_ON = """on:
  push:
    tags: ["app-v*"]
  workflow_dispatch:
"""
BODY = """jobs:
  release:
    steps:
      - run: |
          gh release create "$TAG" app-release.apk
"""


def _workflow(on: str) -> str:
    return f"name: app-release\n{on}{BODY}"


def _filters(on: str) -> dict[str, list[str]]:
    found = apkworkflow.push_filters(_workflow(on))
    assert found is not None
    return found


def test_push_filters_read_tags_and_branches_ignore_in_both_list_forms() -> None:
    assert _filters(SIGNAL_BOT_ON) == {"tags": ["app-v*"]}
    assert _filters("on:\n  push:\n    tags-ignore:\n      - 'x*'\n      - 'y*'\n") == {
        "tags-ignore": ["x*", "y*"]
    }
    assert _filters("on:\n  push:\n    branches-ignore: [dev, 'wip/**']\n") == {
        "branches-ignore": ["dev", "wip/**"]
    }


@pytest.mark.parametrize(
    "filters",
    [{"tags": ["app-v*"]}, {"tags-ignore": ["x*"]}, {"tags": ["v*"], "paths": ["app/**"]}],
)
def test_a_tag_only_trigger_does_not_take_a_branch_push(filters: dict[str, list[str]]) -> None:
    assert not apkworkflow.takes(filters, "main", ["README.md"])
    assert not apkworkflow.takes(filters, "main", ["app/main.dart"])


def test_with_branches_and_tags_the_branch_is_judged_by_branches_and_paths() -> None:
    filters = {"branches": ["main"], "tags": ["app-v*"], "paths": ["app/**"]}
    assert apkworkflow.takes(filters, "main", ["app/main.dart"])
    assert not apkworkflow.takes(filters, "main", ["README.md"])
    assert not apkworkflow.takes(filters, "dev", ["app/main.dart"])


def test_branches_ignore_refuses_a_matching_branch() -> None:
    filters = {"branches-ignore": ["dev", "wip/**"]}
    assert not apkworkflow.takes(filters, "dev", ["a"])
    assert not apkworkflow.takes(filters, "wip/x/y", ["a"])
    assert apkworkflow.takes(filters, "main", ["a"])
    assert apkworkflow.takes({**filters, "tags": ["v*"]}, "main", ["a"])


def test_branches_and_branches_ignore_are_both_applied() -> None:
    filters = {"branches": ["release/**"], "branches-ignore": ["release/old"]}
    assert apkworkflow.takes(filters, "release/new", ["a"])
    assert not apkworkflow.takes(filters, "release/old", ["a"])
    assert not apkworkflow.takes(filters, "main", ["a"])


def test_branches_and_paths_only_workflows_behave_as_before() -> None:
    filters = _filters("on:\n  push:\n    branches: [main]\n    paths: ['app/**']\n")
    assert filters == {"branches": ["main"], "paths": ["app/**"]}
    assert apkworkflow.takes(filters, "main", ["app/a"])
    assert not apkworkflow.takes(filters, "main", ["README.md"])
    assert not apkworkflow.takes(filters, "dev", ["app/a"])
    assert apkworkflow.takes(_filters("on:\n  push:\n"), "any", ["a"])
    assert apkworkflow.takes(_filters("on:\n  push:\n    paths-ignore: ['docs/**']\n"), "main", ["a"])


def _repo(world: Env, on: str) -> Path:
    repo = make_repo(world, files={"README.md": "x\n", ".github/workflows/app-release.yml": _workflow(on)})
    (repo / "app").mkdir()
    (repo / "app" / "main.dart").write_text("x\n", encoding="utf-8")
    sh(repo, "git", "add", "-A")
    sh(repo, "git", "commit", "-q", "-m", "app change")
    return repo


def test_release_workflow_is_none_for_the_signal_bot_tag_only_workflow(world: Env) -> None:
    repo = _repo(world, SIGNAL_BOT_ON)
    assert apkworkflow.release_workflow(repo, "main") is None


def test_release_workflow_still_finds_a_branch_and_paths_workflow(world: Env) -> None:
    repo = _repo(world, "on:\n  push:\n    branches: [main]\n    paths: ['app/**']\n")
    assert apkworkflow.release_workflow(repo, "main") == "app-release.yml"
    assert apkworkflow.release_workflow(repo, "dev") is None


def test_release_workflow_finds_a_workflow_with_branches_and_tags(world: Env) -> None:
    repo = _repo(world, "on:\n  push:\n    branches: [main]\n    tags: ['v*']\n")
    assert apkworkflow.release_workflow(repo, "main") == "app-release.yml"


def test_a_green_run_that_skipped_its_release_jobs_owes_the_pixel_nothing(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """signal-bot ci.yml at 0aa74ed: `on: push: branches: [main]`, the apk job gated by a job-level `if`."""
    base = fakes(world, monkeypatch)
    (base / "releases.json").write_text(json.dumps([{"tag_name": "v1", "target_commitish": "b" * 40}]))
    (base / "jobs.json").write_text(
        json.dumps(
            {"jobs": [{"name": "changes", "conclusion": "success"}, {"name": "apk", "conclusion": "skipped"}]}
        )
    )
    run_dir = world.root / "card-0"
    apkhost.main([str(run_dir), "kuhyx/demo", "a" * 40, "ci.yml", "com.kuhy.demo"])
    record = read_json(run_dir / "apk" / "exit.json")
    assert isinstance(record, dict)
    assert record["ok"] is True
    assert "skipped apk, published no release" in str(record["tail"])
    assert not [c for c in calls(base) if "install" in c]


def test_a_green_run_that_skipped_nothing_and_published_nothing_is_still_reported(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch)
    (base / "releases.json").write_text(json.dumps([{"tag_name": "v1", "target_commitish": "b" * 40}]))
    run_dir = world.root / "card-0"
    apkhost.main([str(run_dir), "kuhyx/demo", "a" * 40, "ci.yml", "com.kuhy.demo"])
    record = read_json(run_dir / "apk" / "exit.json")
    assert isinstance(record, dict)
    assert record["exit"] == apkguard.NO_RELEASE
