"""Test a big suite of the faster mode with several testers on the one program that one `flutter` compiles.

In parts with a flutter each, every part compiled for itself: three times 17 s for kartka's tests and 6 s for flutter's
own program that starts them, 106 of the run's 132 s of CPU, and a seed (flutter_warm.py) held the tests of one part
only (1b05a45d, 2026-12-26). Here one flutter gets all the files. In its view (flutter_view.py) this file stands where
the SDK's `flutter_tester` is: it starts that program once per share of the files and keeps what each one prints.

Flutter's program asks the compiled tests which files there are. `OneProgram` puts a choice there (`MINE`) while flutter
still compiles the tests. When a newer flutter writes another program, one tester runs all the files, as without this.

Standard library only, like flutter_parts.py, which loads it.
"""

from __future__ import annotations

import json
import os
import runpy
import subprocess
import sys
import threading
import time
from pathlib import Path

SHARES = "TODOIMPL_TESTER_SHARES"  # the folder with a `<n>.files` per tester; `<n>` gets what it prints
MINE = "TODOIMPL_TESTER_FILES"  # the list of one tester
CODES = "codes"  # the testers' exit codes, in SHARES
FOLDER = "isolate_spawning_tester"  # in the build dir, flutter's name
ROOT = "root_test_isolate_spawner"
CHILD = "child_test_isolate_spawner"
IMPORT = "import 'dart:ffi';\n"
ASKS = "testPaths = paths;"
PICKS = f"""final Set<String> mine = io.File(io.Platform.environment['{MINE}']!).readAsLinesSync().toSet();
      testPaths = paths.where((String p) => mine.remove(Uri.decodeComponent(Uri.parse(p).path))).toList();
      if (mine.isNotEmpty) {{
        io.stderr.writeln('Not compiled: $mine');
        io.exit(70);
      }}"""
LOOK = 0.03  # seconds between two looks at what flutter wrote


class OneProgram(threading.Thread):
    """Changes flutter's program that starts the tests, and gives its compiler a seed of its own."""

    def __init__(
        self, build: Path, runs: list[subprocess.Popen[bytes]], seed: tuple[Path, Path] | None = None
    ) -> None:
        """Clear what an earlier run left in the build dir `build`: a file there is from now on made by `runs`.

        `seed`: a copy of what an earlier run compiled of that program, and where the compiler looks for it.
        """
        super().__init__(daemon=True)
        self.at = build / FOLDER
        self.runs = runs
        self.seed = seed
        for name in (f"{ROOT}.dart", f"{ROOT}.dill", f"{CHILD}.dill"):
            (self.at / name).unlink(missing_ok=True)

    def run(self) -> None:
        """Flutter writes both sources, compiles the tests, then its own program."""
        source = self.at / f"{ROOT}.dart"
        text = ""
        while not text.endswith("}\n"):
            if not self._wait(source):
                return
            text = source.read_text(encoding="utf-8")
        if text.count(ASKS) != 1 or IMPORT not in text:
            return
        half = source.with_suffix(".half")
        half.write_text(
            text.replace(IMPORT, f"{IMPORT}import 'dart:io' as io;\n", 1).replace(ASKS, PICKS), encoding="utf-8"
        )
        half.replace(source)
        if self.seed and self._wait(self.at / f"{CHILD}.dill"):  # the first compiler has read its seed
            self.seed[0].replace(self.seed[1])

    def _wait(self, path: Path) -> bool:
        while any(run.poll() is None for run in self.runs):
            if path.exists():
                return True
            time.sleep(LOOK)
        return False


def hand_out(folder: Path, shares: list[list[str]]) -> None:
    """Write each tester's list of files, by their paths in the view."""
    for number, share in enumerate(shares):
        (folder / f"{number}.files").write_text("".join(f"{path}\n" for path in share), encoding="utf-8")


def said(folder: Path, code: int) -> tuple[list[str], list[int]]:
    """Return what each tester printed, and the exit codes of flutter (it said `code`) and of each."""
    if not (folder / CODES).exists():
        return [], [code]
    codes = json.loads((folder / CODES).read_text(encoding="utf-8"))
    texts = [(folder / str(n)).read_text(encoding="utf-8", errors="replace") for n in range(len(codes))]
    return texts, [next((c for c in codes if c), code), *codes]  # (flutter turns each failure into 1)


def main(args: list[str]) -> int:
    """Run the real tester with `args` once per share, side by side."""
    here = Path(__file__).resolve()
    tester = str(here.with_name("flutter-view") / "sdk/bin/cache/artifacts/engine/linux-x64/flutter_tester")
    folder = Path(os.environ[SHARES])
    if MINE.encode() not in Path(args[-1]).read_bytes():
        os.execv(tester, [tester, *args])
    runs: list[subprocess.Popen[bytes]] = []
    runpy.run_path(str(here.with_name("flutter_checked.py")))["pass_signals"](runs)
    for files in sorted(folder.glob("*.files")):
        with files.with_suffix("").open("wb") as out:
            env = {**os.environ, MINE: str(files)}
            runs.append(
                subprocess.Popen(
                    [tester, *args], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env
                )
            )
    codes = [run.wait() for run in runs]
    (folder / CODES).write_text(json.dumps(codes), encoding="utf-8")
    return next((1 for code in codes if code), 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
