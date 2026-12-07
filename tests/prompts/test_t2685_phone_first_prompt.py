"""T2685: the live check's phone-first prompt and one ABI per build (runner side: tests/runner/)."""

from __future__ import annotations

from dataclasses import replace

from todoimpl.prompts import PromptContext, build

FIRST = "The Pixel is attached: test the app on it first, skip the emulator."


def test_t2685_no_build_names_both_abis(ctx: PromptContext) -> None:
    for text in (build("live_check", ctx), build("live_check", replace(ctx, pixel=True))):
        assert "android-arm64,android-x64" not in text
        assert "PHONE_DEPLOY_ABI" not in text
    first = build("live_check", replace(ctx, pixel=True))
    assert (
        "Build any other target (desktop, emulator) only after the phone build is installed and checked."
        in first
    )
    assert "If the Pixel leaves adb before you are done, go on with the emulator:" in first
    assert first.count("Never install, force-stop") == 1  # the rules come once, at the end of the fallback


def test_t2685_an_attached_phone_wait_keeps_its_own_prompt(ctx: PromptContext) -> None:
    text = build("live_check", replace(ctx, pixel=True, phone={"criteria": ["C3"], "app_dir": "/apps/demo"}))
    assert "The Pixel is attached now: skip the emulator." in text
    assert FIRST not in text
    assert "Verify only C3" in text
