"""A C++ build that fills every CPU runs with no other build (d2c43923)."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest
from test_runner_buildroom import GONE, QUEUE_SH, _build, _pin, _ticket, base, env
from todoimpl.runner import buildqueue, buildroom

__all__ = ["base", "env"]  # the fixtures

VCPKG = "cmake -B b -G Ninja -DVCPKG_MANIFEST_DIR=x"


@pytest.mark.parametrize(
    ("state", "ahead", "mine"),
    [
        ("held", VCPKG, "flutter build apk"),
        ("held", "flutter build apk", VCPKG),
        ("wait", "cmake --build b", "flutter build apk"),  # else later builds would keep it waiting
    ],
)
def test_a_build_that_needs_every_cpu_goes_with_no_other(
    base: Path, env: dict[str, str], state: str, ahead: str, mine: str
) -> None:
    _pin(90000)
    with _ticket(base, 1, state, ahead) as other, _ticket(base, 2, "wait", mine) as own:
        assert buildqueue._short(Path(own.name), [Path(other.name)])
        assert not buildqueue._short(Path(own.name), [])
    (base / "group").write_text("0::/a-card.scope\n")  # the gate runs these tests in a capped.sh scope
    with _ticket(base, 1, state, ahead):
        build = _build({**env, "TODOIMPL_BUILD_CGROUP_FILE": str(base / "group")}, *mine.split())
        time.sleep(0.6)
        assert build.poll() is None
    said = build.communicate(timeout=15)[1]
    assert build.returncode == 0
    assert "a slot is free but a C++ build needs every CPU" in said


@pytest.mark.parametrize(
    ("command", "whole"),
    [
        ("ninja", True),
        ("/usr/bin/ninja -C b", True),
        ("cmake --build b", True),
        (VCPKG, True),
        ("cmake -B b", False),  # it only configures
        ("flutter test test/ninja_test.dart", False),
        ("flutter build apk", False),
    ],
)
def test_the_wrapper_and_the_board_know_the_same_builds_that_need_every_cpu(
    command: str, whole: bool
) -> None:
    since = "2026-12-27 20:00:00"
    line = f"{GONE} held card-1 ({command}) since {since}"
    shell = subprocess.run(["bash", "-c", f'source "{QUEUE_SH}"; whole "{line}"'], check=False).returncode
    assert buildroom.whole(buildqueue.Ticket(1, GONE, "held", "card-1", command, since)) is whole
    assert (shell == 0) is whole


def test_a_cpp_build_in_a_capped_scope_leaves_the_other_cpus_free(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "7").mkdir()
    group = tmp_path / "7" / "cgroup"
    group.write_text("0::/user.slice/todoimpl.slice/capped-1.scope\n")
    monkeypatch.setattr(buildroom, "PROC", tmp_path)
    assert not buildroom.whole(buildqueue.Ticket(1, 7, "held", "card-1", "ninja", ""))
    monkeypatch.setenv("TODOIMPL_BUILD_CGROUP_FILE", str(group))
    call = f'source "{QUEUE_SH}"; whole "7 held card-1 (ninja) since 2026-12-27 20:00:00"'
    assert subprocess.run(["bash", "-c", call], check=False).returncode == 1
