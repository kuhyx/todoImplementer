"""Lend a no-limit step the shared libraries the system's Chromium misses.

Arch is rolling: simdutf 9.5.0 (2026-12-31) took `libsimdutf.so.37` away before Chromium was rebuilt for the next
one. Every test that opens a browser went red, in repos that had nothing to fix (mpv-watch-tracker, 8 tickets).
The package that had the library is still in pacman's cache: the one file is copied to `<run root>/lent-libs`, and
the step alone finds it there (`LD_LIBRARY_PATH`). Nothing on the system changes. Once Chromium is rebuilt it
misses nothing, so nothing is lent. A library that is not in the cache stays missing, and the step goes red.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path

from todoimpl.board.state import run_root

BROWSER = Path("/usr/lib/chromium/chromium")  # what /usr/bin/chromium starts
PACKAGES = Path("/var/cache/pacman/pkg")
MISSING = re.compile(r"^\s*(\S+\.so\S*) => not found", re.MULTILINE)
TIMEOUT = 20.0


def missing(program: Path) -> list[str]:
    """Return the libraries `program` needs and the system does not have."""
    if not program.is_file():
        return []
    done = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["ldd", str(program)],  # noqa: S607
        capture_output=True, text=True, timeout=TIMEOUT, check=False, env={**os.environ, "LC_ALL": "C"},
    )  # fmt: skip
    return sorted(set(MISSING.findall(done.stdout)))


def _fetch(soname: str, packages: Path, to: Path) -> bool:
    """Copy `soname` to the folder `to` from the newest cached package that has it; say whether one had."""
    stem = soname.removeprefix("lib").split(".so")[0]
    found = [p for p in packages.glob(f"{stem}-[0-9]*.pkg.tar.*") if p.suffix != ".sig"]
    to.mkdir(parents=True, exist_ok=True)
    for package in sorted(found, key=lambda p: p.stat().st_mtime, reverse=True):
        with tempfile.TemporaryDirectory(dir=to, prefix=".new-") as new:
            subprocess.run(  # noqa: S603 - fixed argv, no shell
                ["bsdtar", "-xf", str(package), "-C", new, "--include", f"usr/lib/{soname}*"],  # noqa: S607
                capture_output=True, timeout=TIMEOUT, check=False,
            )  # fmt: skip
            library = Path(new, "usr/lib", soname)  # a link to the file with the full version
            if library.is_file():
                library.resolve().replace(to / soname)
                return True
    return False


def env(browser: Path | None = None, packages: Path | None = None) -> dict[str, str]:
    """Return the `LD_LIBRARY_PATH` that lets Chromium start, or nothing when it misses nothing we can lend."""
    to = run_root() / "lent-libs"
    try:
        lent = [
            (to / name).is_file() or _fetch(name, packages or PACKAGES, to) for name in missing(browser or BROWSER)
        ]
    except (OSError, subprocess.SubprocessError):
        return {}
    if not any(lent):
        return {}
    return {"LD_LIBRARY_PATH": os.pathsep.join(filter(None, [str(to), os.environ.get("LD_LIBRARY_PATH")]))}
