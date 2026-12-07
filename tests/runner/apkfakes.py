"""T2686 fakes: a `gh` that knows CI runs and releases, an `adb` that installs fake APKs, a release repo."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from runnerfakes import Env, executable

SHA_KEY = "<sha>"  # in runs.json / releases.json: the fake gh puts the asked commit there
WORKFLOW = """name: release-apk
on:
  push:
    branches: [main]
    # only what ends up in the APK
    paths:
      - 'app/**'
      - '.github/workflows/release-apk.yml'
  workflow_dispatch:
jobs:
  release:
    steps:
      - run: |
          cp build/app-release.apk "demo-1.0.9-build.$code.apk"
          gh release create "v1.0.9-build.$code" "demo-1.0.9-build.$code.apk" --prerelease
"""
GRADLE = 'android {\n    defaultConfig {\n        applicationId = "com.kuhy.demo"\n    }\n}\n'
FILES = {
    "README.md": "demo\n",
    ".github/workflows/release-apk.yml": WORKFLOW,
    "app/android/app/build.gradle.kts": GRADLE,
}
GREEN = [{"databaseId": 7, "status": "completed", "conclusion": "success", "url": "https://gh/run/7"}]
RED = [{"databaseId": 7, "status": "completed", "conclusion": "failure", "url": "https://gh/run/7"}]
RELEASE = [
    {
        "tag_name": "v1.0.9-build.12",
        "target_commitish": SHA_KEY,
        "assets": [{"name": "demo-1.0.9-build.12.apk"}],
    }
]

GH = r"""
import json, os, sys
from pathlib import Path
base = Path(os.environ["FAKE_GH_DIR"])
args = sys.argv[1:]
with (base / "calls").open("a") as log:
    log.write(" ".join(args) + "\n")
def load(name, sha):
    path = base / name
    return json.loads(path.read_text().replace("<sha>", sha)) if path.exists() else []
if args[:2] == ["run", "list"]:
    sha = args[args.index("--commit") + 1]
    (base / "sha").write_text(sha)  # the releases target the commit last asked about
    print(json.dumps(load("runs.json", sha)))
elif args[0] == "api" and "/releases" in args[1]:
    sha = (base / "sha").read_text().strip() if (base / "sha").exists() else ""
    print(json.dumps(load("releases.json", sha)))
elif args[:2] == ["release", "download"]:
    name, folder = args[args.index("--pattern") + 1], Path(args[args.index("-D") + 1])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(name)
elif args[0] == "api":
    print("false")
"""

ADB = r"""
import os, re, sys
from pathlib import Path
base = Path(os.environ["FAKE_APK_ADB"])
args = sys.argv[1:]
with (base / "calls").open("a") as log:
    log.write(" ".join(args) + "\n")
if args == ["devices"]:
    print("List of devices attached")
    for line in (base / "devices").read_text().splitlines() if (base / "devices").exists() else []:
        print(line.replace(" ", "\t"))
    sys.exit(0)
rest = args[2:]
if rest[:2] == ["install", "-r"]:
    said = (base / "install_out").read_text() if (base / "install_out").exists() else "Success"
    print(said)
    if "Success" in said:
        found = re.search(r"(\d+\.\d+\.\d+)-build\.(\d+)", Path(rest[2]).read_text())
        (base / "installed").write_text(f"{found.group(1)} {found.group(2)}")
    sys.exit(0 if "Success" in said else 1)
if rest[:3] == ["shell", "dumpsys", "package"]:
    if (base / "installed").exists():
        name, code = (base / "installed").read_text().split()
        print(f"    versionCode={code} minSdk=24 targetSdk=36\n    versionName={name}")
    sys.exit(0)
sys.exit(2)
"""


def fakes(
    world: Env, monkeypatch: Any, *, runs: list[dict[str, Any]] | None = None, pixel: bool = True
) -> Path:
    """Put the fake gh and adb on the world's PATH; return their shared state dir."""
    base = world.tmp / "apkfakes"
    base.mkdir(exist_ok=True)
    (base / "gh.py").write_text(GH, encoding="utf-8")
    (base / "adb.py").write_text(ADB, encoding="utf-8")
    executable(world.bin / "gh", f'#!/bin/sh\nexec "{sys.executable}" "{base / "gh.py"}" "$@"\n')
    executable(world.bin / "adb", f'#!/bin/sh\nexec "{sys.executable}" "{base / "adb.py"}" "$@"\n')
    monkeypatch.setenv("FAKE_GH_DIR", str(base))
    monkeypatch.setenv("FAKE_APK_ADB", str(base))
    monkeypatch.delenv("TODOIMPL_ADB", raising=False)
    monkeypatch.setenv("PHONE_PROTECT_FILE", str(base / "protect.txt"))
    for key, value in {"POLL": "0.05", "APPEAR": "1", "RUN_MAX": "2"}.items():
        monkeypatch.setenv(f"TODOIMPL_APK_{key}", value)
    (base / "runs.json").write_text(json.dumps(GREEN if runs is None else runs), encoding="utf-8")
    (base / "releases.json").write_text(json.dumps(RELEASE), encoding="utf-8")
    plug(base, pixel=pixel)
    return base


def plug(base: Path, *, pixel: bool) -> None:
    """Attach or detach the fake Pixel."""
    (base / "devices").write_text("23181JEGR08034 device\n" if pixel else "", encoding="utf-8")


def calls(base: Path, tool: str = "") -> list[str]:
    """Every fake gh and adb call so far (`tool`: only lines starting with it)."""
    path = base / "calls"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return [line for line in lines if line.startswith(tool)]
