"""The PC page is built only when a file it is made from changed (scripts/build_page.sh, 21b9c44a-0)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "scripts" / "build_page.sh"
FLUTTER = '#!/bin/bash\necho BUILT\nmkdir -p build/web\necho x >build/web/main.dart.js\neval "$DURING"\n'


def test_an_unchanged_app_is_not_built_again(tmp_path: Path) -> None:
    for name, text in {
        "bin/flutter": FLUTTER,
        "bin/dart": "#!/bin/bash\necho Dart 1\n",
        "app/lib/a.dart": "a",
        "app/lib/config/firebase_local.dart": "f",
        "app/test/t.dart": "t",
        ".gitignore": "build/\n",
    }.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
    (tmp_path / "scripts").mkdir()
    shutil.copy(SCRIPT, tmp_path / "scripts")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    env = {
        **os.environ,
        "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
        "PAGE_STORE": str(tmp_path / "store"),
    }

    def built() -> bool:
        done = subprocess.run(
            ["bash", "scripts/build_page.sh"],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        return "BUILT" in done.stdout

    page = tmp_path / "app/build/web/main.dart.js"
    assert built()
    assert not built()
    shutil.rmtree(tmp_path / "app/build")  # another checkout of the same files, as the deploy after a gate
    assert not built()
    assert page.read_text(encoding="utf-8") == "x\n"
    (tmp_path / "app/test/t.dart").write_text("t2", encoding="utf-8")
    assert not built()  # a test is no part of the page
    (tmp_path / "app/lib/a.dart").write_text("b", encoding="utf-8")
    assert built()
    assert not built()
    # A pull while the build stands in the queue: which files the page is of is unknown, so it is rebuilt.
    (tmp_path / "app/lib/a.dart").write_text("c", encoding="utf-8")
    env["DURING"] = "echo d >lib/a.dart"
    assert built()
    env["DURING"] = ""
    assert built()
    assert not built()
    (tmp_path / "app/lib/a.dart").write_text("c", encoding="utf-8")
    assert built()  # nor was it kept as the old version's page
