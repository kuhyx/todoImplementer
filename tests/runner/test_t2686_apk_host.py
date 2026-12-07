"""T2686: which push owes the Pixel a CI release APK, and the host that installs it (fake gh and adb)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from apkfakes import FILES, RED, WORKFLOW, calls, fakes, plug
from runnerfakes import Env, make_repo, sh
from todoimpl.runner import apkhost, apkworkflow
from todoimpl.runner.files import read_json

SHA = "a" * 40


def _host(world: Env) -> dict[str, object]:
    run_dir = world.root / "card-0"
    apkhost.main([str(run_dir), "kuhyx/demo", SHA, "release-apk.yml", "com.kuhy.demo"])
    record = read_json(run_dir / "apk" / "exit.json")
    assert isinstance(record, dict)
    return record


def _commit(repo: Path, rel: str) -> None:
    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
    (repo / rel).write_text("x\n", encoding="utf-8")
    sh(repo, "git", "add", "-A")
    sh(repo, "git", "commit", "-q", "-m", "change")


def test_t2686_a_push_inside_the_paths_filter_owes_the_release(world: Env) -> None:
    repo = make_repo(world, files=FILES)
    _commit(repo, "app/lib/main.dart")
    assert apkworkflow.release_workflow(repo, "main") == "release-apk.yml"
    assert apkworkflow.release_workflow(repo, "dev") is None  # branches: [main]
    assert apkworkflow.package(repo) == "com.kuhy.demo"


def test_t2686_a_push_outside_the_paths_filter_or_with_no_release_workflow_owes_nothing(world: Env) -> None:
    repo = make_repo(world, files=FILES)
    _commit(repo, "scripts/deploy.sh")  # the PC side only: CI builds no APK for it
    assert apkworkflow.release_workflow(repo, "main") is None
    plain = make_repo(world, "plain")
    _commit(plain, "app/lib/main.dart")
    assert apkworkflow.release_workflow(plain, "main") is None


@pytest.mark.parametrize(
    ("text", "filters"),
    [
        ("on: push\n", {}),
        ("on: [pull_request]\n", None),
        ("'on':\n  push:\n    paths-ignore: ['docs/**']\n", {"paths-ignore": ["docs/**"]}),
        (WORKFLOW, {"branches": ["main"], "paths": ["app/**", ".github/workflows/release-apk.yml"]}),
    ],
)
def test_t2686_push_filters_read_the_plain_yaml_forms(text: str, filters: object) -> None:
    assert apkworkflow.push_filters(text) == filters


def test_t2686_globs_and_negation_follow_github() -> None:
    paths = {"paths": ["app/**", "!app/docs/**", "*.fvmrc"]}
    assert apkworkflow.takes(paths, "main", ["app/lib/a/b.dart"])
    assert not apkworkflow.takes(paths, "main", ["app/docs/x.md"])
    assert apkworkflow.takes(paths, "main", ["x.fvmrc"])
    assert not apkworkflow.takes(paths, "main", ["sub/x.fvmrc"])
    assert not apkworkflow.takes({"paths-ignore": ["**.md"]}, "main", ["README.md"])


def test_t2686_the_host_installs_the_release_and_checks_its_version(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch)
    record = _host(world)
    assert record["ok"] is True
    assert "installed com.kuhy.demo 1.0.9 (12) from release v1.0.9-build.12" in str(record["tail"])
    assert any(c.startswith("-s 23181JEGR08034 install -r ") for c in calls(base, "-s"))
    assert not [c for c in calls(base) if "uninstall" in c or "pm clear" in c]


def test_t2686_the_host_skips_the_install_when_the_pixel_has_that_build_or_newer(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch)
    (base / "installed").write_text("1.0.10 13", encoding="utf-8")
    record = _host(world)
    assert record["ok"] is True
    assert "already has com.kuhy.demo 1.0.10 (13)" in str(record["tail"])
    assert not [c for c in calls(base) if " install " in c]


def test_t2686_no_pixel_is_exit_30_after_the_release_is_found(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch, pixel=False)
    record = _host(world)
    assert (record["ok"], record["exit"]) == (False, 30)
    assert "the phone is unreachable" in str(record["tail"])
    assert "v1.0.9-build.12" in str(record["tail"])
    plug(base, pixel=True)
    assert _host(world)["ok"] is True


def test_t2686_a_red_ci_run_is_reported_with_its_link(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    fakes(world, monkeypatch, runs=RED)
    record = _host(world)
    assert (record["ok"], record["exit"]) == (False, apkhost.CI_RED)
    assert record["tail"] == "CI run https://gh/run/7 of release-apk.yml ended failure"


def test_t2686_a_run_that_never_shows_up_or_never_ends_times_out(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    fakes(world, monkeypatch, runs=[])
    monkeypatch.setenv("TODOIMPL_APK_APPEAR", "0.2")
    record = _host(world)
    assert record["exit"] == apkhost.NO_RELEASE
    assert "no release-apk.yml run for aaaaaaaaaaaa on GitHub" in str(record["tail"])
    fakes(world, monkeypatch, runs=[{"status": "in_progress", "url": "https://gh/run/8"}])
    monkeypatch.setenv("TODOIMPL_APK_RUN_MAX", "0.2")
    record = _host(world)
    assert record["exit"] == apkhost.LATE
    assert "https://gh/run/8 still in_progress" in str(record["tail"])


def test_t2686_a_signature_refusal_is_reported_never_worked_around(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch)
    (base / "install_out").write_text("Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: signatures do not match]")
    record = _host(world)
    assert record["exit"] == apkhost.SIGNER
    assert "never uninstalls" in str(record["tail"])
    assert [c for c in calls(base) if " install " in c] == [c for c in calls(base) if "install -r" in c]
    assert not [c for c in calls(base) if "uninstall" in c]


def test_t2686_a_protected_package_is_never_installed(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    base = fakes(world, monkeypatch)
    (base / "protect.txt").write_text("com.kuhy.demo\n", encoding="utf-8")
    record = _host(world)
    assert record["exit"] == apkhost.PROTECTED
    assert not [c for c in calls(base) if "install" in c]


def test_t2686_a_release_with_no_apk_for_the_commit_is_reported(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch)
    (base / "releases.json").write_text(json.dumps([{"tag_name": "v1", "target_commitish": "b" * 40}]))
    record = _host(world)
    assert record["exit"] == apkhost.NO_RELEASE
    assert "no release of kuhyx/demo targets aaaaaaaaaaaa" in str(record["tail"])
