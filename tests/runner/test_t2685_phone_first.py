"""T2685: a live check that starts with the Pixel in adb builds for the phone and tests there first.

kuhy, 2026-12-07: "first build for the phone so we can test and use it asap, then build for all other
versions". Before, every live check built one fat arm64+x64 APK for the emulator, tested there, staged the
phone, and only then built again for the Pixel, with both ABIs again. Each build now names one ABI: the
Pixel's slot deploy is arm64 only (phone_deploy's default for the Pixel serial), the emulator's x64 only.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from phonefakes import SERIAL, fake_adb
from todoimpl.runner import phone

if TYPE_CHECKING:
    from runnerfakes import Env


def test_t2685_pixel_here_reads_adb(world: Env) -> None:
    adb = fake_adb(world)
    assert phone.pixel_here() is False
    (adb / "devices").write_text(f"{SERIAL} device\n", encoding="utf-8")
    assert phone.pixel_here() is True
    (adb / "devices").write_text(f"{SERIAL} unauthorized\n", encoding="utf-8")
    assert phone.pixel_here() is False
