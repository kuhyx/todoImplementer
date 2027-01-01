"""Write the one test file that a coverage run of a package compiles: it calls the main() of every test file.

`flutter_parts.py` calls `bundle`; `DOCS-turns-builds-speed.md` says which packages ask for it.
Standard library only: buildlock.py copies this file next to the wrapper for the system python.
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

# What another file's call of main() would lose: library annotations (`vm` is where every bundle runs), and goldens
# beside the test file.
ALONE = re.compile(
    r"""^@(?:TestOn(?!\(\s*['"]vm['"]\s*\))|Skip|Tags|Timeout|OnPlatform|Retry)\b|matchesGoldenFile""", re.MULTILINE
)
# What makes a file's own process answer every HTTP request with 400: flutter_test's binding.
BINDING = re.compile(r"\btestWidgets\(|\bensureInitialized\(")
NEAR = re.compile(r"""^import\s+['"](?!\w+:)([^'"]+)['"]""", re.MULTILINE)
# In one program the first widget test sets that for all files after it, so a file without one gets the network back:
# leetcode-guard's servers and clients failed on it (562f5735).
OWN_NETWORK = """
void ownNetwork(String file, void Function() tests) => group(file, () {
  final fake = HttpOverrides.current;
  HttpOverrides.global = null;
  tests();
  HttpOverrides.global = fake;
  HttpOverrides? before;
  setUpAll(() {
    before = HttpOverrides.current;
    HttpOverrides.global = null;
  });
  tearDownAll(() => HttpOverrides.global = before);
});
"""


def _config(file: Path) -> Path | None:
    """Return the flutter_test_config.dart flutter runs `file` in: the nearest one above it."""
    return next((c for d in file.parents if (c := d / "flutter_test_config.dart").exists()), None)


def _binds(file: Path, seen: set[Path]) -> bool:
    """Return whether `file`, or a file beside it that it imports, uses flutter_test's binding."""
    seen.add(file)
    try:
        text = file.read_text(encoding="utf-8")
    except OSError:
        return True  # a generated import: leave the file as it is
    near = {Path(os.path.normpath(file.parent / name)) for name in NEAR.findall(text)}
    return bool(BINDING.search(text)) or any(_binds(other, seen) for other in near - seen if other not in seen)


def sort_out(files: list[Path]) -> tuple[list[list[Path]], list[Path]]:
    """Return the files that can share a program, by the config they run in, the biggest set first, and the others.

    One live or golden test once kept a whole suite out of the mode: kartka's 540 files then compiled one by one,
    and a coverage run took 263 s, 73 % of it compiling (de806170, d2c43923).
    """
    sets: dict[Path | None, list[Path]] = {}
    for file in files:
        if not ALONE.search(file.read_text(encoding="utf-8")):
            sets.setdefault(_config(file), []).append(file)
    shared = sorted((found for found in sets.values() if len(found) > 1), key=len, reverse=True)
    together = {file for found in shared for file in found}
    return shared, [file for file in files if file not in together]


def bundle(files: list[Path]) -> Path | None:
    """Write the test file that runs all `files` as one program; None when one of them must run on its own."""
    configs = {_config(f) for f in files}
    if len(files) < 2 or len(configs) > 1:
        return None
    if any(ALONE.search(f.read_text(encoding="utf-8")) for f in files):
        return None
    where = Path("build/bundle") / hashlib.sha256("\n".join(map(str, files)).encode()).hexdigest()[:12]
    lines = ["import 'package:flutter_test/flutter_test.dart';"]
    lines += [f"import '{os.path.relpath(f, where)}' as t{n};" for n, f in enumerate(files)]
    config = configs.pop()
    own = {f for f in files if not (config and _binds(config, set())) and not _binds(f, set())}
    if own and len(own) < len(files):
        lines.insert(0, "import 'dart:io';")
    else:
        own = set()  # no file fakes the network, or each one does
    start, end = "void main() {", "}"
    if config:  # flutter looks for it above the generated file, where there is none
        lines.append(f"import '{os.path.relpath(config, where)}' as config;")
        start, end = "Future<void> main() => config.testExecutable(() {", "});"
    calls = [f"  {'ownNetwork' if f in own else 'group'}('{f}', t{n}.main);" for n, f in enumerate(files)]
    lines += ["", start, *calls, end, OWN_NETWORK if own else ""]
    where.mkdir(parents=True, exist_ok=True)
    (where / "all_test.dart").write_text("\n".join(lines), encoding="utf-8")
    return where / "all_test.dart"
