"""Build shims bound a build's cost: `fvm` locks like `flutter`, tests run 4 wide, builds run at nice 19."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock

# gate_cap.sh's slice: the wrapper runs the tool as it is there (in_gate); the night run has these
under_lock = pytest.mark.skipif(
    "/gatecap.slice/" in Path("/proc/self/cgroup").read_text(), reason="a capped git hook skips the queue"
)
# A fake tool: logs its argv, whether it holds the build lock, and its niceness.
PROBE = (
    '#!/bin/bash\nprintf "%s|held=%s|nice=%s\\n" "$*" "${TODOIMPL_BUILD_LOCK_HELD:-0}" "$(nice)"'
    ' >> "$PROBE_LOG"\n'
)


@pytest.fixture
def probe(tmp_path: Path) -> tuple[Path, Path]:
    """Return the shim dir and the log the fake tools append to."""
    shims = buildlock.ensure(buildlock.root())
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    for tool in ("flutter", "fvm", "cargo"):
        executable(fakebin / tool, PROBE)
    return shims, tmp_path / "probe.log"


def _run(probe: tuple[Path, Path], *argv: str) -> str:
    shims, log = probe
    path = f"{shims}:{log.parent / 'fakebin'}:{os.environ['PATH']}"
    base = {k: v for k, v in os.environ.items() if k != "TODOIMPL_BUILD_LOCK_HELD"}
    env = {**base, "PATH": path, buildlock.CARD_VAR: "c", "PROBE_LOG": str(log)}
    subprocess.run(argv, env=env, check=True, capture_output=True, timeout=30)
    return log.read_text().strip()


@under_lock
def test_t2488_fvm_flutter_runs_under_the_build_lock(probe: tuple[Path, Path]) -> None:
    assert (probe[0] / "fvm").exists()
    assert "held=1" in _run(probe, "fvm", "flutter", "build", "apk")


@pytest.mark.parametrize("argv", [("flutter", "test"), ("fvm", "flutter", "test")])
def test_t2489_flutter_test_without_a_width_runs_four_wide(
    probe: tuple[Path, Path], argv: tuple[str, ...]
) -> None:
    assert (
        _run(probe, *argv, "test/a_test.dart").split("|")[0].endswith("test --concurrency=4 test/a_test.dart")
    )


@pytest.mark.parametrize("flag", ["-j2", "--concurrency=8", "--concurrency", "-j"])
def test_t2489_an_explicit_width_stays(probe: tuple[Path, Path], flag: str) -> None:
    out = _run(probe, "flutter", "test", flag, "3")
    assert "--concurrency=4" not in out
    assert out.startswith(f"test {flag} 3|")


def test_t2489_other_flutter_commands_are_untouched(probe: tuple[Path, Path]) -> None:
    assert _run(probe, "flutter", "build", "apk").startswith("build apk|")


@pytest.mark.parametrize(
    ("argv", "named", "want"),
    [
        (("flutter", "test", "--platform", "chrome"), "", "chromium"),
        (("fvm", "flutter", "test", "--platform=chrome", "test/a_test.dart"), "", "chromium"),
        (("flutter", "test", "--platform", "chrome"), "/opt/mine", "mine"),
        (("flutter", "test", "test/chrome_test.dart"), "", ""),
        (("flutter", "run", "--platform", "chrome"), "", ""),
    ],
)
def test_8fa2e08f_a_browser_test_gets_a_real_browser(
    probe: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    argv: tuple[str, ...],
    named: str,
    want: str,
) -> None:
    fakebin = probe[1].parent / "fakebin"
    executable(fakebin / "chromium", PROBE)
    executable(fakebin / argv[0], '#!/bin/bash\necho "browser=${CHROME_EXECUTABLE##*/}" >>"$PROBE_LOG"\n')
    monkeypatch.setenv("TODOIMPL_TEST_BROWSERS", f"{fakebin}/google-chrome-stable {fakebin}/chromium")
    monkeypatch.setenv("CHROME_EXECUTABLE", named)
    assert _run(probe, *argv) == f"browser={want}"


MARK = "# buildlock: one-compile\nconcurrency: 3\n"
FAST = "--experimental-faster-testing"


@pytest.mark.parametrize(
    ("argv", "fast"),
    [
        (("flutter", "test"), True),
        (("fvm", "flutter", "test", "--reporter=compact"), True),
        (("flutter", "test", "-j2", "test/ui"), True),
        (("flutter", "test", "test/a_test.dart", "test/b_test.dart"), True),
        (("flutter", "test", "test/a_test.dart"), False),
        (("flutter", "test", "--coverage"), False),
        (("flutter", "test", "integration_test"), False),
        (("flutter", "test", "--platform=chrome"), False),
        (("flutter", "build", "apk"), False),
    ],
)
def test_38ffe144_a_package_that_asks_compiles_its_tests_once(
    probe: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, argv: tuple[str, ...], fast: bool
) -> None:
    package = probe[1].parent / "package"
    package.mkdir()
    (package / "dart_test.yaml").write_text(MARK)
    monkeypatch.chdir(package)
    assert (FAST in _run(probe, *argv)) is fast


def test_38ffe144_other_packages_keep_one_engine_per_file(
    probe: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    package = probe[1].parent / "package"
    package.mkdir()
    monkeypatch.chdir(package)
    assert FAST not in _run(probe, "flutter", "test")
    (package / "dart_test.yaml").write_text("concurrency: 3\n")
    assert FAST not in _run(probe, "flutter", "test")


@under_lock
def test_t2490_a_build_runs_at_the_lowest_priority(probe: tuple[Path, Path]) -> None:
    assert _run(probe, "cargo", "build").endswith("|nice=19")


@under_lock
def test_t2497_a_build_lands_on_nice_19_from_a_negative_shim_niceness(probe: tuple[Path, Path]) -> None:
    # ananicy-cpp renices every bash, the shim too, to -4, and `nice -n 19` then started the build at 15.
    log = probe[1]
    logger = '#!/bin/bash\nprintf "nice-args=%s\\n" "$*" >> "$PROBE_LOG"\nexec /usr/bin/nice "$@"\n'
    executable(log.parent / "fakebin" / "nice", logger)
    _run(probe, "cargo", "build")
    step = int(log.read_text().split("nice-args=-n ", 1)[1].split()[0])
    assert -20 + step >= 19  # the lowest niceness a shim can have still ends at 19


@under_lock
def test_t2498_a_suite_run_under_the_lock_still_probes_unlocked(
    probe: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    # `make test-shard` runs pytest under the uv shim, which exports the held flag: the probe drops it.
    monkeypatch.setenv("TODOIMPL_BUILD_LOCK_HELD", "1")
    assert _run(probe, "cargo", "build").endswith("|nice=19")


def test_gradle_reads_the_tuning_as_three_properties_with_room_for_r8() -> None:
    """9b61aed5: gradlew splits GRADLE_OPTS like a shell; C1 without a bigger code cache breaks R8."""
    words = shlex.split(buildlock.TUNING["GRADLE_OPTS"])
    props = dict(word.removeprefix("-D").split("=", 1) for word in words)
    assert set(props) == {"org.gradle.daemon", "org.gradle.workers.max", "org.gradle.jvmargs"}
    flags = props["org.gradle.jvmargs"].split()
    # 55e0bf5f: one GC thread and a heap that grew from 256 MB stopped a build for 7.3 of its 49 s.
    assert {"-Xmx3g", "-Xms2g", "-XX:+UseParallelGC", "-XX:TieredStopAtLevel=1"} <= set(flags)
    assert "-XX:ReservedCodeCacheSize=256m" in flags
    assert "-XX:+UseSerialGC" not in flags  # two collectors: the JVM does not start


@under_lock
@pytest.mark.parametrize(
    ("jvm", "own"),
    [
        ("-Xmx3g", False),
        ('"-Xmx3g -XX:+UseSerialGC -XX:TieredStopAtLevel=1 -XX:ReservedCodeCacheSize=256m"', False),
        ("-Xmx6g", True),
    ],
)
def test_a_card_opened_before_a_deploy_builds_with_the_new_gradle_flags(
    tmp_path: Path, jvm: str, own: bool
) -> None:
    """9b61aed5: its environment is from its start, 69 s for a 42 s build; flags a caller chose itself stay."""
    shims = buildlock.ensure(buildlock.root())
    fakebin, out = tmp_path / "fakebin", tmp_path / "opts"
    fakebin.mkdir()
    executable(fakebin / "flutter", f'#!/bin/bash\nprintf %s "$GRADLE_OPTS" > {out}\n')
    old = f"-Dorg.gradle.daemon=false -Dorg.gradle.workers.max=4 -Dorg.gradle.jvmargs={jvm}"
    env = {**os.environ, "PATH": f"{shims}:{fakebin}:/usr/bin:/bin", "GRADLE_OPTS": old}
    env.pop("TODOIMPL_BUILD_LOCK_HELD", None)
    subprocess.run([str(shims / "flutter"), "build", "apk"], env=env, check=True, timeout=20)
    assert out.read_text(encoding="utf-8") == (old if own else buildlock.TUNING["GRADLE_OPTS"])


@pytest.mark.skipif(shutil.which("magick") is None, reason="needs ImageMagick")
def test_a_card_gives_imagemagick_one_gb_of_ram() -> None:
    """2026-12-24: without a limit one sheet of 700 screenshots took 12 GB of the cards' 18."""
    env = {**os.environ, **buildlock.turn_env("c-0")}
    done = subprocess.run(
        ["magick", "-list", "resource"], env=env, capture_output=True, text=True, check=True, timeout=20
    )
    limits = dict(line.strip().split(": ", 1) for line in done.stdout.splitlines() if ": " in line)
    assert (limits["Memory"], limits["Map"]) == ("1GiB", "4GiB")


@under_lock
@pytest.mark.parametrize("empty", [None, ""])
def test_a_build_with_no_gradle_flags_gets_the_tuned_ones(tmp_path: Path, empty: str | None) -> None:
    """b146b6a9: a release of the app store runs in a unit of its own, without GRADLE_OPTS: 340 s of CPU, not 142."""
    shims = buildlock.ensure(buildlock.root())
    fakebin, out = tmp_path / "fakebin", tmp_path / "opts"
    fakebin.mkdir()
    executable(fakebin / "flutter", f'#!/bin/bash\nprintf %s "$GRADLE_OPTS" > {out}\n')
    env = {k: v for k, v in os.environ.items() if k not in ("GRADLE_OPTS", "TODOIMPL_BUILD_LOCK_HELD")}
    env |= {"PATH": f"{shims}:{fakebin}:/usr/bin:/bin"} | ({} if empty is None else {"GRADLE_OPTS": empty})
    subprocess.run([str(shims / "flutter"), "build", "apk"], env=env, check=True, timeout=20)
    assert out.read_text(encoding="utf-8") == buildlock.TUNING["GRADLE_OPTS"]


@under_lock
@pytest.mark.parametrize("own", [[], ["-Dorg.gradle.jvmargs=-Xmx6g"]])
def test_a_gradlew_with_no_flags_gets_the_tuned_ones(tmp_path: Path, own: list[str]) -> None:
    """b146b6a9: gradlew reads GRADLE_OPTS before its java comes to the build slot: a lint took 143 s of CPU."""
    shims = buildlock.ensure(buildlock.root())
    fakebin, out = tmp_path / "fakebin", tmp_path / "args"
    fakebin.mkdir()
    executable(fakebin / "java", f'#!/bin/bash\nprintf "%s\\n" "$@" > {out}\n')
    env = {k: v for k, v in os.environ.items() if k not in ("GRADLE_OPTS", "TODOIMPL_BUILD_LOCK_HELD")}
    env["PATH"] = f"{shims}:{fakebin}:/usr/bin:/bin"
    call = [*own, "-Dorg.gradle.appname=gradlew", "-jar", "gradle/wrapper/gradle-wrapper.jar", ":app:lintVitalRelease"]
    subprocess.run([str(shims / "java"), *call], env=env, check=True, timeout=20)
    tuned = [] if own else shlex.split(buildlock.TUNING["GRADLE_OPTS"])
    assert out.read_text(encoding="utf-8").splitlines() == [*tuned, *call]
