"""A session's release APK builds only the ABI its device runs (T2483/T2506/T2687).

A cold `flutter build apk --release` compiled Dart AOT for arm, arm64 and x64 and held a build slot 62 s under
load. The Pixel is arm64 and the emulator x64, so `make apk` drops 32-bit arm; CI still builds the fat APK.
T2506: without disabling lint the `lintVitalAnalyzeRelease` + `lintVitalReportRelease` phases pushed cold from
~13 s toward 67 s and blocked a build slot. Lint disabled: warm ~13 s, cold ~24 s (was 67 s).
T2687: arm64+x64 held a slot 62 s again; `make apk` now builds the one ABI of its device.
"""

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def recipe(target: str) -> str:
    """Return the recipe lines of one Makefile target."""
    return (ROOT / "Makefile").read_text().split(f"\n{target}:\n", 1)[1].split("\n\n", 1)[0]


def make_apk_dry(**env: str) -> str:
    """Return the command `make -n apk` would run with [env] on top of a clean environment."""
    clean = {k: v for k, v in os.environ.items() if k not in {"ADB_SERIAL", "APK_ABI", "APK_ARGS"}}
    out = subprocess.run(
        ["make", "-n", "--no-print-directory", "apk"],
        cwd=ROOT,
        env={**clean, **env},
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.strip()


def test_t2483_make_apk_builds_a_release_apk() -> None:
    assert "flutter build apk --release --target-platform $(APK_ABI)" in recipe("apk")


def test_t2687_make_apk_builds_one_abi_for_its_device() -> None:
    # The fat arm64+x64 APK ran two frontend compiles and two gen_snapshots and held a build slot 62 s.
    assert make_apk_dry().endswith("--target-platform android-arm64")
    assert make_apk_dry(ADB_SERIAL="emulator-5554").endswith("--target-platform android-x64")
    assert make_apk_dry(ADB_SERIAL="1A2B3C4D").endswith("--target-platform android-arm64")
    assert make_apk_dry(APK_ABI="android-x64").endswith("--target-platform android-x64")
    assert "," not in make_apk_dry().split("--target-platform", 1)[1]


def test_t2483_claude_md_names_make_apk_and_ci_keeps_every_abi() -> None:
    assert "- apk: `make apk`" in (ROOT / "CLAUDE.md").read_text()
    assert "--target-platform" not in (ROOT / ".github" / "workflows" / "app.yml").read_text()


def test_t2506_gradle_lint_disabled_for_live_check() -> None:
    build_gradle = (ROOT / "app" / "android" / "app" / "build.gradle.kts").read_text()
    assert "lint {" in build_gradle
    assert "checkReleaseBuilds = false" in build_gradle


def test_t2506_gradle_configuration_cache_disabled() -> None:
    gradle_properties = (ROOT / "app" / "android" / "gradle.properties").read_text()
    # Flutter Gradle plugin calls Task.project at execution time; unsupported with config cache
    assert "org.gradle.configuration-cache=true" not in gradle_properties
