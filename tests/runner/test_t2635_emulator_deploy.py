"""T2635: a deploy that cannot reach the Pixel runs on an emulator, and the Pixel gets it once it attaches."""

import json
import time
from pathlib import Path

import pytest
from phonefakes import SERIAL, fake_adb
from runnerfakes import Env, make_repo
from schedfakes import boot
from todoimpl.runner import deploy, deployhost, phoneowed, worktree
from todoimpl.runner.deploy import DeployFailedError
from todoimpl.runner.phone_sched import PhoneWatcher

CARD = "abcd1234-0"
REPO = "kuhyx/demo"
# exit 30 (Pixel unreachable) unless the deploy points at an emulator; there it exits $EMU_EXIT
DEPLOY = (
    'case "${ADB_SERIAL:-}" in emulator-*) echo "on $ADB_SERIAL as $TODOIMPL_DEPLOY_TARGET"; '
    'exit "${EMU_EXIT:-0}";; *) echo "phone 23181JEGR08034 unreachable"; exit 30;; esac'
)
EMULATOR = (
    '#!/bin/bash\necho "$1 $EMULATOR_HOLDER" >> "$EMU_LOG"\n'
    'case "$1" in serial) echo emulator-5554 ;; boot|stop) echo "$1" ;; *) exit 2 ;; esac\n'
)


def _tree(world: Env, monkeypatch: pytest.MonkeyPatch, *, emulator: bool = True) -> tuple[Path, Path]:
    make_repo(world)
    script = world.tmp / "emulator_run.sh"
    if emulator:
        script.write_text(EMULATOR, encoding="utf-8")
        script.chmod(0o755)
    monkeypatch.setenv("TODOIMPL_EMULATOR", str(script))
    monkeypatch.setenv("EMU_LOG", str(world.tmp / "emu.log"))
    wt = worktree.add(world.src / "demo", world.root, CARD)
    return wt.path, world.root / CARD


def _emu_calls(world: Env) -> list[str]:
    path = world.tmp / "emu.log"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def test_t2635_no_pixel_deploys_to_the_emulator_and_owes_the_pixel(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    wt, run_dir = _tree(world, monkeypatch)
    got = deploy.run(wt, run_dir, CARD, REPO, DEPLOY)
    assert got.passed
    assert "on emulator-5554 as emulator" in got.tail
    assert "the Pixel was unreachable" in got.tail
    assert _emu_calls(world) == [f"{c} todoimpl-deploy-{CARD}" for c in ("boot", "serial", "stop")]
    owed = phoneowed.owed(world.root)
    assert list(owed) == [REPO]
    assert owed[REPO]["command"] == DEPLOY


def test_t2635_a_red_emulator_keeps_the_phone_wait_and_says_why(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    wt, run_dir = _tree(world, monkeypatch)
    monkeypatch.setenv("EMU_EXIT", "3")
    with pytest.raises(DeployFailedError) as red:
        deploy.run(wt, run_dir, CARD, REPO, DEPLOY)
    assert red.value.exit_code == 30  # the phone wait (appfix.phone_wait) still sees the Pixel as why
    assert "the emulator deploy failed too (exit 3)" in red.value.tail
    assert phoneowed.owed(world.root) == {}


def test_t2635_no_emulator_is_the_old_phone_wait(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    wt, run_dir = _tree(world, monkeypatch, emulator=False)
    with pytest.raises(DeployFailedError) as red:
        deploy.run(wt, run_dir, CARD, REPO, DEPLOY)
    assert red.value.exit_code == 30
    assert "emulator" not in red.value.tail
    assert _emu_calls(world) == []


def test_t2635_an_emulator_green_is_never_reused_for_the_pixel(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    wt, run_dir = _tree(world, monkeypatch)
    deploy.run(wt, run_dir, CARD, REPO, DEPLOY)
    record = json.loads((run_dir / deployhost.DEPLOY_DIR / deployhost.EXIT_FILE).read_text(encoding="utf-8"))
    assert record["ok"]
    assert "emudeploy.sh" in record["command"]
    deploy.run(wt, run_dir, CARD, REPO, DEPLOY)  # a resumed Ship tries the Pixel again first
    assert _emu_calls(world).count(f"boot todoimpl-deploy-{CARD}") == 2


def _settle(root: Path, repo: str) -> dict[str, object]:
    record = phoneowed.run_dir(root, repo) / deployhost.DEPLOY_DIR / deployhost.EXIT_FILE
    deadline = time.monotonic() + 30
    while not record.is_file():
        assert time.monotonic() < deadline, "the Pixel deploy never reported"
        time.sleep(0.05)
    return json.loads(record.read_text(encoding="utf-8"))


def test_t2635_the_pixel_gets_the_owed_deploy_from_origin_when_it_attaches(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_repo(world)
    monkeypatch.setenv("DEPLOY_LOG", str(world.tmp / "deploys"))
    phoneowed.owe(world.root, REPO, "exit 9", "c0ffee", 1.0)
    assert phoneowed.pay(world.root, 2.0) is True
    assert "running" in phoneowed.owed(world.root)[REPO]
    assert _settle(world.root, REPO)["ok"]  # origin's own CLAUDE.md deploy line, not the stored one
    assert phoneowed.pay(world.root, 3.0) is False
    assert phoneowed.owed(world.root) == {}
    assert (world.tmp / "deploys").read_text(encoding="utf-8").splitlines() == ["deployed"]
    assert not (phoneowed.run_dir(world.root, REPO) / "wt").exists()


def test_t2635_a_red_pixel_deploy_backs_off_then_gives_up(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_repo(world)
    monkeypatch.setenv("DEPLOY_EXIT", "7")
    phoneowed.owe(world.root, REPO, "x", "c0ffee", 1.0)
    now = 10.0
    for _ in range(phoneowed.MAX_TRIES):
        assert phoneowed.pay(world.root, now) is True
        _settle(world.root, REPO)
        now += 1
        assert phoneowed.pay(world.root, now) is False  # settled red: waits out its backoff
        now += phoneowed.BACKOFF * phoneowed.MAX_TRIES
    data = json.loads((world.root / phoneowed.FILE).read_text(encoding="utf-8"))
    assert REPO not in data
    assert "shim-deploy-output" in data["given_up"][REPO]["tail"]


def test_t2635_a_push_while_the_pixel_deploy_runs_is_deployed_after_it(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_repo(world)
    phoneowed.owe(world.root, REPO, "x", "c0ffee", 1.0)
    phoneowed.pay(world.root, 2.0)
    phoneowed.owe(world.root, REPO, "x", "beef", 3.0)  # a newer emulator deploy while the Pixel one runs
    _settle(world.root, REPO)
    assert phoneowed.pay(world.root, 4.0) is True  # green, but it predates the newer push: deployed again
    entry = phoneowed.owed(world.root)[REPO]
    assert (entry["commit"], entry["running"], entry["tries"]) == ("beef", 4.0, 1)
    assert "again" not in entry


def test_t2635_the_phone_watcher_pays_only_while_the_pixel_is_attached(world: Env) -> None:
    adb = fake_adb(world, "")
    sched, _ = boot(world)  # it makes the demo repo
    try:
        watcher = PhoneWatcher(sched)
        assert watcher.tick() is False  # nothing owed: adb is not even asked
        phoneowed.owe(world.root, REPO, "x", "c0ffee", 1.0)
        assert watcher.tick() is False  # owed, but no Pixel
        assert "running" not in phoneowed.owed(world.root)[REPO]
        (adb / "devices").write_text(f"{SERIAL} device\n", encoding="utf-8")
        assert watcher.tick() is True
        _settle(world.root, REPO)
        watcher.tick()
        assert phoneowed.owed(world.root) == {}
    finally:
        sched.close()
