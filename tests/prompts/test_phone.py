"""The phone-last prompt lines: emulator first, staged phone_ready.json, then the attached verification."""

from __future__ import annotations

from todoimpl.prompts.kind import HINTS, Kind

READY = {
    "app_dir": "/apps/demo",
    "deploy_cmd": "phone_deploy.sh /apps/demo --release --slot --stage install",
    "criteria": ["C3", "C7"],
    "checks": "the toggle survives a restart",
}


RULE = "Never install, force-stop, kill, clear, uninstall or launch any non-slot package"


def test_t1834_flutter_driver_hint_carries_the_rule() -> None:
    assert "any non-slot package" in HINTS[Kind.FLUTTER]
    assert "exit 46" in HINTS[Kind.FLUTTER]
