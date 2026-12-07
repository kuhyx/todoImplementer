"""T2686: Ship of a push that CI turns into an APK release closes only once that APK is on the Pixel.

kuhy, 2026-12-07: "for me done means installed and deployed on phone/target device". ab42e0a7-0
(diet-guard) read done after its push and PC deploy while the Pixel kept 1.0.204.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from apkfakes import FILES, GREEN, RED, calls, fakes, plug
from runnerfakes import Env, FakeClient, make_repo, task
from schedfakes import CARD, LIVE_OK, PLAN, reply, state, wait, wait_stage
from todoimpl.board import status as board_status
from todoimpl.runner import shipfix
from todoimpl.runner.phone_sched import PhoneWatcher
from todoimpl.runner.scheduler import Scheduler

if TYPE_CHECKING:
    import pytest

BODY = "done: app/lib/hello.dart exists"
IMPL = (
    {"_fake": "write", "path": "app/lib/hello.dart", "text": "// hi\n"},
    {"_fake": "result", "text": "C1: done - cat shows hi\n\nD: done"},
)


FIX = reply("bumped the build and pushed\n\nD: done")


def _boot(world: Env, fixes: int = 0) -> tuple[Scheduler, FakeClient]:
    make_repo(world, files=FILES)
    client = FakeClient({"abcd1234": task(body=BODY)})
    for turn in (PLAN, IMPL, LIVE_OK, *[FIX] * fixes):
        world.script("abcd1234", *turn)
    sched = Scheduler(client, world.root, check_timeout=20)
    sched.start(CARD, auto_ship=True)
    wait_stage(world, sched, "gate")
    sched.ship(CARD)
    return sched, client


def _status(world: Env) -> board_status.Status:
    return board_status.compute(task(body=BODY), state(world), live=False, limit_until=None)


def test_t2686_the_card_waits_in_shipping_for_ci_then_installs_and_closes(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch, runs=[{"status": "in_progress", "url": "https://gh/run/7"}])
    monkeypatch.setenv("TODOIMPL_APK_RUN_MAX", "60")
    sched, client = _boot(world)
    try:
        wait(lambda: str(state(world).extra.get("ship_step", "")).startswith("waiting for CI run"))
        st = state(world)
        assert st.stage == "shipping"  # parts read built, not done (board/parts.py DEPLOYED)
        assert client.closed == []
        (base / "runs.json").write_text(json.dumps(GREEN), encoding="utf-8")
        st = wait_stage(world, sched, "shipped", turns=3)
        assert len(client.closed) == 1
        assert "installed com.kuhy.demo 1.0.9 (12)" in client.closed[0][1]
        assert any("install -r" in c for c in calls(base, "-s"))
    finally:
        sched.close()


def test_t2686_no_pixel_waits_for_it_not_done_and_installs_when_it_attaches(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch, pixel=False)
    sched, client = _boot(world)
    try:
        st = wait_stage(world, sched, "failed", turns=3)
        assert "phone_update" in st.extra
        assert str(st.error).startswith("pushed and deployed, not on the phone: release v1.0.9-build.12")
        assert _status(world) == board_status.Status.WAITING_PHONE_UPDATE
        assert client.closed == []
        assert sched.phone_updates() == [CARD]
        plug(base, pixel=True)
        assert PhoneWatcher(sched).tick() is True
        st = wait_stage(world, sched, "shipped", turns=3)
        assert "phone_update" not in st.extra
        assert len(client.closed) == 1
        assert any("install -r" in c for c in calls(base, "-s"))
    finally:
        sched.close()


def test_t2686_a_red_ci_run_goes_to_a_fix_turn_with_its_log_then_installs(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch, runs=RED)
    (base / "ci_log").write_text("build\tFAIL: lib/main.dart:3: Undefined name 'hello'", encoding="utf-8")
    sched, client = _boot(world, fixes=1)
    try:
        wait(lambda: state(world).extra.get("deploy_fixes") == 1)
        (base / "runs.json").write_text(json.dumps(GREEN), encoding="utf-8")  # what the session's fix did
        st = wait_stage(world, sched, "shipped", turns=3)
        prompt = world.calls()[-1]["prompt"]
        assert "CI run https://gh/run/7 of release-apk.yml ended failure" in prompt
        assert "Undefined name 'hello'" in prompt  # the failed steps' log, from gh run view --log-failed
        assert "the CI release workflow (release-apk.yml)" in prompt
        assert st.extra["deploy_fixes"] == 1
        assert len(client.closed) == 1
        assert any("install -r" in c for c in calls(base, "-s"))
    finally:
        sched.close()


def test_t2686_a_ci_run_red_after_the_fix_turns_stops_the_card_in_needs_you(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch, runs=RED)
    sched, client = _boot(world, fixes=2)
    try:
        st = wait_stage(world, sched, "failed", turns=5)
        assert "CI run https://gh/run/7 of release-apk.yml ended failure" in str(st.error)
        assert len(world.calls()) == 5  # plan, implement, live check, two fix turns
        assert "phone_update" not in st.extra
        assert _status(world) == board_status.Status.NEEDS_YOU
        assert client.closed == []
        assert not calls(base, "-s")  # nothing touched the phone
    finally:
        sched.close()


def test_t2686_a_signer_mismatch_goes_to_kuhy_at_once_and_never_installs(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch)
    (base / "sig_release").write_text("cd" * 32, encoding="utf-8")
    sched, client = _boot(world)
    try:
        st = wait_stage(world, sched, "failed", turns=3)
        assert "not kuhy's release key" in str(st.error)
        assert len(world.calls()) == 3  # no fix turn: kuhy decides
        assert _status(world) == board_status.Status.NEEDS_YOU
        assert client.closed == []
        assert not [c for c in calls(base, "-s") if "install" in c]
    finally:
        sched.close()


def test_t2686_a_ci_run_still_going_after_the_limit_is_asked_again_later_not_kuhy(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = fakes(world, monkeypatch, runs=[{"status": "queued", "url": "https://gh/run/7"}])
    monkeypatch.setenv("TODOIMPL_APK_RUN_MAX", "0.3")
    sched, client = _boot(world)
    try:
        st = wait_stage(world, sched, "paused_retry")
        assert "CI run https://gh/run/7 still queued" in st.extra["retry_reason"]
        assert "GitHub is asked again later" in st.extra["retry_reason"]
        assert (st.error, client.closed, len(world.calls())) == (None, [], 3)  # no fix turn, no kuhy
        (base / "runs.json").write_text(json.dumps(GREEN), encoding="utf-8")  # GitHub got to it
        st = wait_stage(world, sched, "shipped", turns=3)
        assert len(client.closed) == 1
        assert any("install -r" in c for c in calls(base, "-s"))
    finally:
        sched.close()


def test_t2686_a_ci_run_late_past_the_ladder_goes_to_kuhy(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    fakes(world, monkeypatch, runs=[{"status": "queued", "url": "https://gh/run/7"}])
    monkeypatch.setenv("TODOIMPL_APK_RUN_MAX", "0.3")
    monkeypatch.setattr(shipfix, "MAX_DEPLOY_WAITS", 0)
    sched, client = _boot(world)
    try:
        st = wait_stage(world, sched, "failed", turns=3)
        assert "CI run https://gh/run/7 still queued" in str(st.error)
        assert _status(world) == board_status.Status.NEEDS_YOU
        assert client.closed == []
    finally:
        sched.close()
