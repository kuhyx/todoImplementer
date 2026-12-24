"""The small lane takes a script that opens one page in one browser, and none that does more (2026-12-24)."""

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
