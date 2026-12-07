"""T2685: a live check that starts with the Pixel in adb builds for the phone and tests there first.

kuhy, 2026-12-07: "first build for the phone so we can test and use it asap, then build for all other
versions". Before, every live check built one fat arm64+x64 APK for the emulator, tested there, staged the
phone, and only then built again for the Pixel, with both ABIs again. Each build now names one ABI: the
Pixel's slot deploy is arm64 only (phone_deploy's default for the Pixel serial), the emulator's x64 only.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from phonefakes import SERIAL, fake_adb
from schedfakes import CARD, IMPL, LIVE_OK, PLAN, boot, wait_stage
from todoimpl.runner import phone

if TYPE_CHECKING:
    from runnerfakes import Env

FIRST = "The Pixel is attached: test the app on it first, skip the emulator."


def _live_prompt(world: Env) -> str:
    return next(c["prompt"] for c in world.calls() if "Live check stage" in str(c.get("prompt", "")))


def test_t2685_a_live_check_with_the_pixel_in_adb_tests_on_the_phone_first(world: Env) -> None:
    adb = fake_adb(world, f"{SERIAL} device")
    sched, _ = boot(world, PLAN, IMPL, LIVE_OK, done_check="true")
    try:
        sched.start(CARD)
        wait_stage(world, sched, "gate")
        prompt = _live_prompt(world)
        assert FIRST in prompt
        assert "~/.claude/scripts/phone_deploy.sh <app_dir> --release --slot --stage" in prompt
        # the emulator is the fallback, after the phone
        assert prompt.index("phone_slot.sh acquire") < prompt.index("emulator_run.sh")
        assert "android-x64" not in prompt
        assert "devices" in (adb / "calls").read_text(encoding="utf-8")
    finally:
        sched.close()


def test_t2685_without_the_pixel_the_live_check_builds_for_the_emulator_only(world: Env) -> None:
    fake_adb(world)
    sched, _ = boot(world, PLAN, IMPL, LIVE_OK, done_check="true")
    try:
        sched.start(CARD)
        wait_stage(world, sched, "gate")
        prompt = _live_prompt(world)
        assert FIRST not in prompt
        assert (
            "Build the emulator's APK: `ADB_SERIAL=emulator-5554 ~/.claude/scripts/phone_deploy.sh" in prompt
        )
        assert "PHONE_DEPLOY_ABI" not in prompt
    finally:
        sched.close()


def test_t2685_pixel_here_reads_adb(world: Env) -> None:
    adb = fake_adb(world)
    assert phone.pixel_here() is False
    (adb / "devices").write_text(f"{SERIAL} device\n", encoding="utf-8")
    assert phone.pixel_here() is True
    (adb / "devices").write_text(f"{SERIAL} unauthorized\n", encoding="utf-8")
    assert phone.pixel_here() is False
