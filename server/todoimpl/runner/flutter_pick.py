"""Read the arguments of a `flutter test`: which are paths, and which test files they mean.

flutter_parts.py calls `pick` before it cuts a run. Standard library only: buildlock.py copies this file too.
"""

from __future__ import annotations

import re
from pathlib import Path

# Options whose value is the next word, so `--name test` is no path.
VALUED = frozenset(
    "--name --plain-name --tags -t --exclude-tags -x --timeout --reporter -r --concurrency -j --dart-define -D"
    " --dart-define-from-file --flavor --test-randomize-ordering-seed --coverage-path --coverage-package".split()
)
# One run only: what these write or pick cannot be put together from parts.
WHOLE = tuple(
    "--file-reporter --total-shards --shard-index --machine --update-goldens --help -h"
    " --platform -d --device-id --start-paused --enable-vmservice".split()
)
WEB_ONLY = re.compile(r"""^@TestOn\(\s*['"](?:browser|chrome|firefox|safari|js|node)['"]\s*\)""", re.MULTILINE)


def pick(args: list[str]) -> tuple[list[str], list[Path], bool] | None:
    """Return `args` without the paths, the test files they mean, and whether browser-only files were left out.

    None: the run must stay whole.
    """
    rest: list[str] = []
    paths: list[Path] = []
    for before, word in zip(["", *args], args, strict=False):
        if word.startswith(WHOLE) or (word.endswith(("json", "github")) and "-r" in f"{before} {word}"):
            return None
        if word.startswith("-") or before in VALUED:
            rest.append(word)
        elif Path(word).exists() and not word.startswith("integration_test"):
            paths.append(Path(word))
        else:
            return None  # `a_test.dart?line=3`, a glob, a typo: flutter's to judge
    found: set[Path] = set()
    for path in paths or [p for p in [Path("test")] if p.is_dir()]:
        found.update(path.rglob("*_test.dart") if path.is_dir() else [path])
    # A browser-only file never runs here, but its dart:ui_web import floods the one compile with errors.
    files = sorted(f for f in found if not WEB_ONLY.search(f.read_text(encoding="utf-8")))
    return rest, files, len(files) < len(found)
