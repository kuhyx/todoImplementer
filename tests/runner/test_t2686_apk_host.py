"""T2686: which push owes the Pixel a CI release APK, and the host that installs it (fake gh and adb)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from apkfakes import FILES, KEY, RED, WORKFLOW, calls, fakes, plug
from runnerfakes import Env, make_repo, sh
from todoimpl.runner import apkguard, apkhost, apkworkflow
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
    assert (record["ok"], record["exit"]) == (False, apkguard.CI_RED)
    assert record["tail"] == "CI run https://gh/run/7 of release-apk.yml ended failure"


def test_t2686_a_run_that_never_shows_up_or_never_ends_times_out(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    fakes(world, monkeypatch, runs=[])
    monkeypatch.setenv("TODOIMPL_APK_APPEAR", "0.2")
    record = _host(world)
    assert record["exit"] == apkguard.NO_RELEASE
    assert "no release-apk.yml run for aaaaaaaaaaaa on GitHub" in str(record["tail"])
    fakes(world, monkeypatch, runs=[{"status": "in_progress", "url": "https://gh/run/8"}])
    monkeypatch.setenv("TODOIMPL_APK_RUN_MAX", "0.2")
    record = _host(world)
    assert record["exit"] == apkguard.LATE
    assert "https://gh/run/8 still in_progress" in str(record["tail"])


def test_t2686_a_signature_refusal_is_reported_never_worked_around(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch)
    (base / "install_out").write_text("Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: signatures do not match]")
    record = _host(world)
    assert record["exit"] == apkguard.SIGNER
    assert "never uninstalls" in str(record["tail"])
    assert [c for c in calls(base) if " install " in c] == [c for c in calls(base) if "install -r" in c]
    assert not [c for c in calls(base) if "uninstall" in c]


def test_t2686_a_protected_app_is_installed_too_data_kept(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The workout app (card d3142f69-0) installs too.

    Kuhy 2026-12-07: "make todo implementer be able to install it itself".
    """
    base = fakes(world, monkeypatch)
    (base / "protect.txt").write_text("com.kuhy.demo\n", encoding="utf-8")
    record = _host(world)
    assert record["ok"] is True
    assert "installed com.kuhy.demo 1.0.9 (12)" in str(record["tail"])
    assert any(c.startswith("-s 23181JEGR08034 install -r ") for c in calls(base, "-s"))
    banned = ("uninstall", "pm clear", "force-stop", "am kill")
    assert not [c for c in calls(base) if any(word in c for word in banned)]


def _debug_signed(world: Env, monkeypatch: pytest.MonkeyPatch, base: Path) -> Path:
    """Put the Pixel's app on this PC's debug key, with the release keystore and key.properties."""
    android = world.tmp / "android"
    (android / "release").mkdir(parents=True)
    (android / "debug.keystore").write_text("debug", encoding="utf-8")
    (android / "release" / "kuhy.jks").write_text("release", encoding="utf-8")
    store = android / "release" / "kuhy.jks"
    props = f"storeFile={store}\nstorePassword=s3cret\nkeyAlias=kuhy\nkeyPassword=s3cret\n"
    (android / "release" / "key.properties").write_text(props, encoding="utf-8")
    monkeypatch.setenv("TODOIMPL_ANDROID_DIR", str(android))
    monkeypatch.setenv("TODOIMPL_DEBUG_SIGNER_SHA256", "cd" * 32)
    (base / "installed").write_text("1.0.8 5", encoding="utf-8")
    (base / "sig_installed").write_text("cd" * 32, encoding="utf-8")
    return android


def test_t2686_a_debug_signed_app_takes_the_release_key_in_place(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kuhy 2026-12-07: "make the phone resilient to losing data when the app gets uninstalled"."""
    base = fakes(world, monkeypatch)
    android = _debug_signed(world, monkeypatch, base)
    record = _host(world)
    assert record["ok"] is True, record
    assert "key rotated from the debug key to the release key, data kept" in str(record["tail"])
    assert (android / "release" / "debug-to-release.lineage").is_file()
    signed = calls(base, "apksigner sign")
    assert len(signed) == 1
    assert "--lineage" in signed[0]
    assert "s3cret" not in "".join(calls(base))  # passwords reach apksigner as env, never argv
    assert any(c.endswith("-rotated.apk") for c in calls(base, "-s") if " install -r " in c)
    assert not [c for c in calls(base) if "uninstall" in c or "pm clear" in c]


def test_t2686_another_key_or_no_release_keystore_is_still_kuhys_call(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch)
    android = _debug_signed(world, monkeypatch, base)
    (android / "release" / "key.properties").unlink()
    assert _host(world)["exit"] == apkguard.SIGNER
    (base / "sig_installed").write_text("ef" * 32, encoding="utf-8")  # not this PC's debug key
    (android / "release" / "key.properties").write_text("storeFile=/nope\n", encoding="utf-8")
    assert _host(world)["exit"] == apkguard.SIGNER
    assert not [c for c in calls(base) if " install " in c or c.startswith("apksigner sign")]


def test_t2686_a_release_with_no_apk_for_the_commit_is_reported(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch)
    (base / "releases.json").write_text(json.dumps([{"tag_name": "v1", "target_commitish": "b" * 40}]))
    record = _host(world)
    assert record["exit"] == apkguard.NO_RELEASE
    assert "no release of kuhyx/demo targets aaaaaaaaaaaa" in str(record["tail"])


def test_t2686_the_red_run_record_carries_its_failed_steps_log(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch, runs=RED)
    (base / "ci_log").write_text("build\tFAIL: Undefined name 'hello'", encoding="utf-8")
    record = _host(world)
    assert "Undefined name 'hello'" in str(record["log"])
    assert "run view 7 -R kuhyx/demo --log-failed" in calls(base, "run view")


def test_t2686_the_install_holds_the_apps_phone_lease_and_releases_it(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch)
    assert _host(world)["ok"] is True
    order = [c.split()[2] for c in calls(base) if c.split()[0] in {"lease", "-s"}]
    lease = calls(base, "lease")
    assert lease[0].startswith("lease todoimpl-apk acquire 23181JEGR08034 --package com.kuhy.demo")
    assert lease[1] == "lease todoimpl-apk release 23181JEGR08034 --package com.kuhy.demo"
    assert order.index("acquire") < order.index("install") < order.index("release")


@pytest.mark.parametrize(("rc", "code"), [(3, apkguard.BUSY), (1, apkguard.LEASE_RED)])
def test_t2686_a_lease_held_elsewhere_or_a_broken_lease_tool_installs_nothing(
    world: Env, monkeypatch: pytest.MonkeyPatch, rc: int, code: int
) -> None:
    base = fakes(world, monkeypatch)
    (base / "lease_rc").write_text(str(rc), encoding="utf-8")
    record = _host(world)
    assert record["exit"] == code
    assert not [c for c in calls(base, "-s") if "install" in c or "pull" in c]


def test_t2686_a_release_signed_by_another_key_than_the_installed_app_is_never_installed(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch)
    (base / "installed").write_text("1.0.8 11", encoding="utf-8")
    (base / "sig_installed").write_text("cd" * 32, encoding="utf-8")
    record = _host(world)
    assert record["exit"] == apkguard.SIGNER
    assert "the Pixel's com.kuhy.demo by cdcdcdcdcdcdcdcd" in str(record["tail"])
    assert any(" pull /data/app/" in c for c in calls(base, "-s"))
    assert not [c for c in calls(base) if "install -r" in c or "uninstall" in c or "pm clear" in c]
    assert calls(base, "lease")[-1].startswith("lease todoimpl-apk release")  # the lease is given back


def test_t2686_a_first_install_must_carry_kuhys_release_key(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch)
    (base / "sig_release").write_text("ef" * 32, encoding="utf-8")
    assert _host(world)["exit"] == apkguard.SIGNER
    (base / "sig_release").write_text(KEY, encoding="utf-8")
    assert _host(world)["ok"] is True


def test_t2686_no_apksigner_installs_nothing(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    base = fakes(world, monkeypatch)
    monkeypatch.setattr(apkguard, "apksigner", lambda: None)
    record = _host(world)
    assert record["exit"] == apkguard.NO_SIGNER
    assert not [c for c in calls(base) if "install -r" in c]


def test_t2686_the_app_may_sit_deep_and_the_workflows_folder_wins(tmp_path: Path) -> None:
    def app(folder: str, package: str) -> None:
        path = tmp_path / folder / "android" / "app" / "build.gradle.kts"
        path.parent.mkdir(parents=True)
        path.write_text(f'android {{ defaultConfig {{ applicationId = "{package}" }} }}\n', encoding="utf-8")

    app("stronglift_replacement/workout_app", "com.kuhy.workout_app")  # screen-locker, card d3142f69-0
    app(".claude/worktrees/agent-1/stronglift_replacement/workout_app", "com.kuhy.stale")
    assert apkworkflow.package(tmp_path) == "com.kuhy.workout_app"
    app("other", "com.kuhy.other")
    flow = tmp_path / ".github" / "workflows" / "release-apk.yml"
    flow.parent.mkdir(parents=True)
    flow.write_text("defaults:\n  run:\n    working-directory: stronglift_replacement/workout_app\n")
    assert apkworkflow.package(tmp_path, "release-apk.yml") == "com.kuhy.workout_app"
    assert apkworkflow.package(tmp_path) == "com.kuhy.other"  # no workflow: the shallowest


def _built(tag: str, target: str) -> dict[str, object]:
    return {"tag_name": tag, "target_commitish": target, "assets": [{"name": f"demo-{tag[1:]}-build.9.apk"}]}


def test_t2686_a_newer_release_that_contains_the_commit_installs(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Live (3443110d-8, 3443110d-35, kuhyx/tutor): 06dfe93 had no release of its own, v1.0.12 on top of it did."""
    base = fakes(world, monkeypatch)
    rows = [_built("v1.0.12", "c" * 40), _built("v1.0.11", "main"), _built("v1.0.10", "main")]
    (base / "releases.json").write_text(json.dumps(rows))
    (base / "contains").write_text("v1.0.12 v1.0.11", encoding="utf-8")
    assert apkhost.release("kuhyx/demo", SHA) == ("v1.0.12", "demo-1.0.12-build.9.apk", "1.0.12", 9)


def test_t2686_a_release_whose_commit_lacks_the_shipped_one_is_no_match(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch)
    (base / "releases.json").write_text(json.dumps([_built("v1.0.11", "main")]))
    with pytest.raises(apkguard.Stop, match="no release of kuhyx/demo targets aaaaaaaaaaaa"):
        apkhost.release("kuhyx/demo", SHA)
