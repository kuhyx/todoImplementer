"""The small lane takes one page in one browser and a few tests of a pure Dart package, and none that does more."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from todoimpl.runner import buildlock

ROOM = Path(buildlock.__file__).with_name("buildlock_room.sh")
ASK = 'HERE=/nowhere LINTERS=" "; source "$1"; shift; is_small "$@"'
LAUNCH = '    b = p.chromium.launch(executable_path="/usr/local/bin/chromium")\n'
SHOT = f"""import time
from pathlib import Path
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
{LAUNCH}    pg = b.new_page()
    for i in range(3):
        pg.screenshot(path=f"{{i}}.png")
    b.close()
"""


def _small(cwd: Path, *argv: str) -> bool:
    asked = subprocess.run(["bash", "-c", ASK, "_", str(ROOM), *argv], cwd=cwd, check=False, timeout=10)
    assert asked.returncode in (0, 1)
    return asked.returncode == 0


@pytest.mark.parametrize("line", ["-q --no-project --with playwright", "--with playwright==1.56.0"])
def test_one_page_in_one_browser_is_small(tmp_path: Path, line: str) -> None:
    """A 37 s picture of the live page stood behind 34 builds (2026-12-24)."""
    (tmp_path / "shot.py").write_text(SHOT)
    assert _small(tmp_path, "uv", "run", *line.split(), "python", "shot.py")
    assert _small(tmp_path.parent, "uv", "run", *line.split(), "python", f"{tmp_path.name}/shot.py")


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(SHOT.replace(LAUNCH, LAUNCH * 2), id="two"),
        pytest.param(SHOT.replace(LAUNCH, "    for _ in range(4):\n    " + LAUNCH), id="loop"),
        pytest.param(
            SHOT.replace(LAUNCH, "    bs = [p.chromium.launch() for _ in range(4)]\n"), id="comprehension"
        ),
        pytest.param(SHOT.replace(LAUNCH, "    def go():\n\n    " + LAUNCH), id="function"),
        pytest.param(SHOT.replace(LAUNCH, ""), id="none"),
        pytest.param("import subprocess\n" + SHOT, id="process"),
        pytest.param("from threading import Thread\n" + SHOT, id="thread"),
        pytest.param("import os\nos.system('flutter build web')\n" + SHOT, id="system"),
        pytest.param("import time, helper\n" + SHOT, id="import"),
        pytest.param("from helper import build\n" + SHOT, id="from"),
        pytest.param("from helper.deep import build\n" + SHOT, id="package"),
        pytest.param("from .helper import build\n" + SHOT, id="relative"),
    ],
)
def test_a_browser_script_that_does_more_is_a_build(tmp_path: Path, text: str) -> None:
    (tmp_path / "helper.py").write_text("")
    (tmp_path / "shot.py").write_text(text)
    assert not _small(tmp_path, "uv", "run", "--with", "playwright", "python", "shot.py")


@pytest.mark.parametrize(
    "line", ["--with playwright python gone.py", "--with torch python shot.py", "python shot.py"]
)
def test_any_other_uv_script_is_a_build(tmp_path: Path, line: str) -> None:
    (tmp_path / "shot.py").write_text(SHOT)
    assert not _small(tmp_path, "uv", "run", *line.split())


@pytest.fixture
def package(tmp_path: Path) -> Path:
    """A Dart package without Flutter: five test files, one live one, and a coverage script."""
    (tmp_path / "pubspec.yaml").write_text("name: x\n# sdk: flutter\nenvironment:\n  sdk: ^3.14.0\n")
    for name in (*(f"test/{c}_test.dart" for c in "abcde"), "test/live/l_test.dart", "tool/cover.dart", "lib/x.dart"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("")
    (tmp_path / "tool/cover.dart").write_text("void main() => Process.start('dart', ['test']);\n")
    return tmp_path


@pytest.mark.parametrize(
    "line",
    [
        "dart test test/a_test.dart",
        "fvm dart test -j 4 -r compact test/a_test.dart test/b_test.dart test/c_test.dart test/d_test.dart",
        "dart test test/a_test.dart?name=x --plain-name sliders -t unit",
        "dart run tool/cover.dart test/a_test.dart lib/x.dart",
        "dart compile exe tool/cover.dart -o /tmp/x",
        "fvm dart compile kernel tool/cover.dart -o build/x.dill",
        "dart compile aot-snapshot tool/cover.dart -o x.aot",
    ],
)
def test_a_few_tests_of_a_pure_dart_package_are_small(package: Path, line: str) -> None:
    """One test file of a server package stood behind Flutter and Android builds (2026-12-25)."""
    assert _small(package, *line.split())


@pytest.mark.parametrize(
    "line",
    [
        "dart test",
        "dart test test",
        "dart test test/a_test.dart test/b_test.dart test/c_test.dart test/d_test.dart test/e_test.dart",
        "dart test test/gone_test.dart",
        "dart test -P live test/a_test.dart",
        "dart test -t live test/a_test.dart",
        "dart test --run-skipped test/a_test.dart",
        "dart test -p chrome test/a_test.dart",
        "dart test test/live/l_test.dart",
        "dart run tool/cover.dart",
        "dart run tool/cover.dart lib/x.dart",
        "dart compile exe tool/cover.dart",
        "dart compile js tool/cover.dart -o x.js",
        "dart compile exe tool/gone.dart -o x",
    ],
)
def test_any_other_dart_run_is_a_build(package: Path, line: str) -> None:
    assert not _small(package, *line.split())


@pytest.mark.parametrize("spec", ["dependencies:\n  flutter:\n    sdk: flutter\n", None])
def test_a_flutter_package_or_no_package_is_a_build(package: Path, spec: str | None) -> None:
    if spec is None:
        (package / "pubspec.yaml").unlink()
    else:
        (package / "pubspec.yaml").write_text(spec)
    assert not _small(package, "dart", "test", "test/a_test.dart")
    assert not _small(package, *"dart compile exe tool/cover.dart -o x".split())
