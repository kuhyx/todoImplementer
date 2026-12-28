"""Light commands skip the build lock: `make` is no shim and `uv run <linter>` runs at once (T2415)."""

from __future__ import annotations

import fcntl
import os
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock, lanes

if TYPE_CHECKING:
    from collections.abc import Iterator

# Inside a git hook the wrapper never waits (buildlock.sh in_gate), so there is nothing to see there.
WAITS = pytest.mark.skipif(
    "/gatecap.slice/" in Path("/proc/self/cgroup").read_text(), reason="a git hook never waits for a slot"
)


@pytest.fixture
def busy(tmp_path: Path) -> Iterator[dict[str, str]]:
    """Another card holds the build lock for the whole test; a fake uv echoes whether it got the lock."""
    base = buildlock.root()
    buildlock.ensure(base)
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    for tool in ("uv", "flutter", "dart", "java", "fvm", "cargo", "ninja"):
        executable(fakebin / tool, f'#!/bin/bash\necho "{tool} $* held=${{TODOIMPL_BUILD_LOCK_HELD:-0}}"\n')
    (base / buildlock.HOLDER).write_text("card-x (godot --import) since 12:00")
    with (base / buildlock.LOCK).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield {**os.environ, "PATH": f"{fakebin}:{os.environ['PATH']}", buildlock.CARD_VAR: "card-s"}


def _wrap(argv: list[str], env: dict[str, str], timeout: float) -> subprocess.CompletedProcess[str]:
    wrapper = str(buildlock.root() / buildlock.WRAPPER)
    return subprocess.run(
        [wrapper, *argv], env=env, capture_output=True, text=True, timeout=timeout, check=False
    )


def test_t2415_make_is_no_shim_and_a_stale_make_shim_is_removed(tmp_path: Path) -> None:
    shims = tmp_path / buildlock.SHIM_DIR
    shims.mkdir()
    (shims / "make").write_text("#!/bin/bash\n")
    buildlock.ensure(tmp_path)
    assert "make" not in buildlock.TOOLS
    assert not (shims / "make").exists()


@pytest.mark.parametrize(
    "argv",
    [
        ["uv", "run", "ruff", "check", "."],
        ["uv", "run", "--frozen", "ruff", "format", "--check", "."],
        ["uv", "run", "--with", "x", "--project", "p", "mypy", "server"],
        ["uv", "run", "-p", "3.15", "--directory", "d", "shellcheck", "a.sh"],
        ["flutter", "analyze", "--fatal-infos"],
        ["dart", "analyze"],
    ],
)
def test_t2415_uv_run_of_a_linter_skips_a_busy_build_lock(busy: dict[str, str], argv: list[str]) -> None:
    done = _wrap(argv, busy, 5)
    assert done.returncode == 0
    assert done.stdout == f"{' '.join(argv)} held=0\n"
    assert "waiting" not in done.stderr


@WAITS
@pytest.mark.parametrize(
    "argv",
    [
        ["uv", "run", "env", "pytest"],
        ["uv", "run", "--with", "ruff", "pytest"],
        ["uv", "build"],
        ["uv", "tool", "run", "pytest"],
        ["uv", "run", "bash", "x.sh"],
        ["flutter", "test"],
        ["dart", "run", "analyze"],
    ],
)
def test_t2415_other_uv_commands_still_wait_for_the_lock(busy: dict[str, str], argv: list[str]) -> None:
    with pytest.raises(subprocess.TimeoutExpired):
        _wrap(argv, busy, 1.5)


@pytest.mark.parametrize(
    "argv",
    [
        ["uv", "pip", "install", "-q", "--target", "deps", "claude-agent-sdk==0.2.204"],
        ["uv", "sync", "--frozen"],
        ["uv", "lock"],
        ["uv", "add", "ruff"],
        ["uv", "venv"],
    ],
)
def test_931dbccf_a_uv_download_holds_no_slot(busy: dict[str, str], argv: list[str]) -> None:
    done = _wrap(argv, busy, 5)
    assert done.returncode == 0
    assert done.stdout == f"{' '.join(argv)} held=0\n"


@pytest.mark.parametrize("argv", [["flutter", "pub", "get"], ["dart", "pub", "get", "--offline"]])
def test_8c36dae9_a_pub_get_holds_no_slot(busy: dict[str, str], argv: list[str]) -> None:
    done = _wrap(argv, busy, 5)
    assert done.returncode == 0
    assert done.stdout == f"{' '.join(argv)} held=0\n"


@pytest.mark.parametrize(
    "argv",
    [
        ["flutter", "--version", "--machine"],
        ["fvm", "flutter", "--version", "--machine"],
        ["fvm", "api", "context"],
        ["cargo", "metadata", "--locked", "--format-version", "1"],
    ],
)
def test_556f758b_a_question_about_the_tools_holds_no_slot(busy: dict[str, str], argv: list[str]) -> None:
    done = _wrap(argv, busy, 5)
    assert done.returncode == 0
    assert done.stdout == f"{' '.join(argv)} held=0\n"


@pytest.mark.parametrize(
    "argv",
    [
        ["ninja", "-C", "build/linux/x64/release", "-t", "recompact"],
        ["ninja", "-C", "build/linux/x64/release", "-t", "restat", "build.ninja"],
        ["ninja", "-tcompdb"],
    ],
)
def test_a_ninja_subtool_holds_no_slot(busy: dict[str, str], argv: list[str]) -> None:
    """CMake runs two of them each time it writes a build: a wsg-grabber deploy stood 2 min for them."""
    done = _wrap(argv, busy, 5)
    assert done.returncode == 0
    assert done.stdout == f"{' '.join(argv)} held=0\n"


@WAITS
@pytest.mark.parametrize(
    "argv", [["ninja"], ["ninja", "-C", "build-tools", "test"], ["ninja", "-j4", "all-t"]]
)
def test_a_ninja_build_still_waits(busy: dict[str, str], argv: list[str]) -> None:
    with pytest.raises(subprocess.TimeoutExpired):
        _wrap(argv, busy, 1.5)


def test_8c36dae9_a_dart_format_holds_no_slot(busy: dict[str, str]) -> None:
    argv = ["dart", "format", "--line-length", "80", "lib"]
    done = _wrap(argv, busy, 5)
    assert done.returncode == 0
    assert done.stdout == f"{' '.join(argv)} held=0\n"


@pytest.mark.parametrize(
    "main", ["sdklib.tool.sdkmanager.SdkManagerCli", "tools.apk.analyzer.ApkAnalyzerCli"]
)
def test_d17fae27_an_android_sdk_download_holds_no_slot(busy: dict[str, str], main: str) -> None:
    argv = [
        "java",
        "-Dcom.android.sdklib.toolsdir=/sdk",
        "-classpath",
        "/sdk/a.jar",
        f"com.android.{main}",
        "x",
    ]
    done = _wrap(argv, busy, 5)
    assert done.returncode == 0
    assert done.stdout == f"{' '.join(argv)} held=0\n"


@WAITS
def test_d17fae27_gradle_still_waits(busy: dict[str, str]) -> None:
    argv = [
        "java",
        "-classpath",
        "gradle-wrapper.jar",
        "org.gradle.wrapper.GradleWrapperMain",
        ":app:logicTest",
    ]
    with pytest.raises(subprocess.TimeoutExpired):
        _wrap(argv, busy, 1.5)


@WAITS
@pytest.mark.parametrize("argv", [["dart", "pub", "global", "run", "x"], ["flutter", "pub", "run", "x"]])
def test_8c36dae9_other_pub_commands_still_wait(busy: dict[str, str], argv: list[str]) -> None:
    with pytest.raises(subprocess.TimeoutExpired):
        _wrap(argv, busy, 1.5)


def test_t2415_the_wrapper_and_the_lanes_share_one_linter_list() -> None:
    text = (buildlock.ensure(buildlock.root()).parent / buildlock.WRAPPER).read_text()
    line = next(ln for ln in text.splitlines() if ln.startswith("readonly LINTERS="))
    assert line.startswith(f'readonly LINTERS=" {" ".join(sorted(buildlock.LINTERS))} " #')
    assert buildlock.LINTERS <= lanes.LIGHT_TOOLS


def test_t2423_coverage_combine_and_report_skip_a_busy_build_lock(busy: dict[str, str]) -> None:
    """`make test-cov` ran `capped.sh uv run coverage combine`: it queued inside the 60 s scope (killed)."""
    combine = ["uv", "run", "--frozen", "coverage", "combine", "-q"]
    for argv in (combine, ["uv", "run", "coverage", "report"]):
        done = _wrap(argv, busy, 5)
        assert done.returncode == 0
        assert "waiting" not in done.stderr
