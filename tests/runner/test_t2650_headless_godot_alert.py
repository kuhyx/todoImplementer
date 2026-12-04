"""T2650: a headless godot from a board turn gets no display, so its alerts never reach kuhy's screen.

Live (e5f5267e-23, 2026-12-04): a Haiku turn timed `godot --headless --path /tmp/empty --quit` on a
project.godot with no main scene; Godot's Linux alert runs zenity even headless, so kuhy kept getting
"ALERT! Error: Can't run project: no main scene defined in the project." and godot blocked on the dialog.
"""

from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock

if TYPE_CHECKING:
    from pathlib import Path

PROBE = '#!/bin/bash\nprintf "%s|x=%s|w=%s\\n" "$*" "${DISPLAY:-}" "${WAYLAND_DISPLAY:-}" >> "$PROBE_LOG"\n'


def _run(tmp_path: Path, *argv: str) -> str:
    shims = buildlock.ensure(buildlock.root())
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir(exist_ok=True)
    executable(fakebin / "godot", PROBE)
    log = tmp_path / "probe.log"
    base = {k: v for k, v in os.environ.items() if k != "TODOIMPL_BUILD_LOCK_HELD"}
    env = {
        **base,
        "PATH": f"{shims}:{fakebin}:{os.environ['PATH']}",
        buildlock.CARD_VAR: "c",
        "PROBE_LOG": str(log),
        "DISPLAY": ":0",
        "WAYLAND_DISPLAY": "wayland-1",
    }
    subprocess.run(argv, env=env, check=True, capture_output=True, timeout=30)
    return log.read_text().strip().splitlines()[-1]


@pytest.mark.parametrize(
    "flags",
    [("--headless",), ("--display-driver", "headless"), ("--display-driver=headless",)],
)
def test_t2650_a_headless_godot_runs_with_no_display(tmp_path: Path, flags: tuple[str, ...]) -> None:
    assert _run(tmp_path, "godot", *flags, "--path", ".", "--quit").endswith("|x=|w=")


def test_t2650_a_windowed_godot_keeps_the_display(tmp_path: Path) -> None:
    assert _run(tmp_path, "godot", "--path", ".").endswith("|x=:0|w=wayland-1")
