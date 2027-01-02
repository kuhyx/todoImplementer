"""Where the Dart twin of a program is (packages/, built by scripts/build_packages.sh).

`~/.config/todoimplementer/python_side` is the way back: with that file every program is the Python one.
"""

from __future__ import annotations

from pathlib import Path

BUILT = ".local/lib/todoimplementer"
PYTHON_SIDE = ".config/todoimplementer/python_side"


def program(package: str, name: str) -> Path | None:
    """Return the built program `name` of a package, None when the Python one has to run."""
    found = Path.home() / BUILT / package / "bundle/bin" / name
    return found if found.exists() and not (Path.home() / PYTHON_SIDE).exists() else None
