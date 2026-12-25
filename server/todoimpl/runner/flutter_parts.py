"""Run a big `flutter test --experimental-faster-testing` as several flutter runs side by side.

`flutter_parts.py FLUTTER ARGS...`, called by buildlock.sh for a package that asks for one compile. In that mode
one flutter_tester runs every test file on one thread: kartka's 516 files took 80 s however wide the run, and a
test that waits a fixed real time starved (1b05a45d). From `FILES_PER_PART` files on, each part gets its
own share of the files, flutter and build dir; below that the plain command runs, in a build dir of its own. A `# buildlock: files-per-part=N` line in dart_test.yaml sets another number.

A coverage run cannot use that mode: flutter compiles each test file on its own and writes each program to the
disk: 26 files took 14 s, and 49-111 s on a busy disk (2637d18d). In a package that asks for it, one generated
file calls the main() of every test file.
A big suite gets one such file and one lcov file per part, and the counts are summed: tutor's 257 files took
277 s as they were (f30d34f9). Tests that share state break in one program, so `# buildlock:
coverage-parts` keeps a program per file and only cuts the suite (539d47e3).

Standard library only: buildlock.py copies this file, `LCOV` and `WARM` next to the wrapper for the system python.
"""

from __future__ import annotations

import fcntl
import hashlib
import itertools
import json
import os
import re
import runpy
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

FILES_PER_PART = 40  # diet-guard: 161 files whole starve at width 4 and take 115 s at width 1, in 4 parts 47 s
SLOW_FILES = re.compile(r"^# buildlock: files-per-part=([1-9]\d*)$", re.MULTILINE)  # (ee631500)
UNBUNDLED = re.compile(r"^# buildlock: coverage-parts$", re.MULTILINE)
LCOV = "flutter_lcov.py"  # adds the parts' coverage up
WARM = "flutter_warm.py"  # starts the parts from what an earlier run compiled
MAX_PARTS = 4  # the usual width of `flutter test` (TEST_JOBS)
WAIT_BYTES = 2000  # what a `runAsync` call weighs beside the size of its file
PART_MB = 2500  # one flutter run's compilers and tester (2026-12-24: four parts took 10 GB)
ROOM_VAR = "TODOIMPL_BUILD_ROOM_FILE"  # tests pin the free memory (MB) in this file, for the wrapper too
SHARE_VAR = "TODOIMPL_BUILD_SHARE"  # MB left for it beside others; empty: alone
CGROUPS = Path("/sys/fs/cgroup")
NO_TESTS = 79  # package:test's exit code when a filter matches nothing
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
# What another file's call of main() would lose: library annotations (`vm` is where every bundle runs), and goldens
# beside the test file.
ALONE = re.compile(
    r"""^@(?:TestOn(?!\(\s*['"]vm['"]\s*\))|Skip|Tags|Timeout|OnPlatform|Retry)\b|matchesGoldenFile""", re.MULTILINE
)
END = re.compile(
    r"^(?:\d+:\d\d )?(?:\+(\d+))?(?: ~(\d+))?(?: -(\d+))?: "  # (the failures-only reporter shows no time)
    r"(?:All (?:other )?tests passed!|Some tests failed\.|All tests skipped\.|No tests ran\.)\s*$"
)


def _split(args: list[str]) -> tuple[list[str], list[Path]] | None:
    """Return `args` without the paths, and the test files they mean; None: the run must stay whole."""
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
    return rest, sorted(f for f in found if not WEB_ONLY.search(f.read_text(encoding="utf-8")))


def _asked() -> str:
    """Return dart_test.yaml, where a package's own lines for this script are."""
    try:
        return Path("dart_test.yaml").read_text(encoding="utf-8")
    except OSError:
        return ""


def _share(files: list[Path], parts: int) -> list[list[Path]]:
    """Deal the files into parts that take about as long as each other, each part in path order.

    A part runs one file at a time. A long file has more to compute, and a widget test can only wait in real time
    inside `runAsync`: one such call takes as long as `WAIT_BYTES` of test code. In four measured suites
    (2026-12-24) the longest part then took 1.14 times its fair share on average; by the size alone 1.22.
    """
    texts = {f: f.read_text(encoding="utf-8") for f in files}
    weights = {f: len(text) + WAIT_BYTES * text.count("runAsync(") for f, text in texts.items()}
    dealt: list[list[Path]] = [[] for _ in range(parts)]
    loads = [0] * parts
    for file in sorted(files, key=lambda f: (-weights[f], f)):
        least = loads.index(min(loads))
        dealt[least].append(file)
        loads[least] += weights[file]
    return [sorted(part) for part in dealt]


def _config(file: Path) -> Path | None:
    """Return the flutter_test_config.dart flutter runs `file` in: the nearest one above it."""
    return next((c for d in file.parents if (c := d / "flutter_test_config.dart").exists()), None)


def _bundle(files: list[Path]) -> Path | None:
    """Write the test file that runs all `files` as one program; None when one of them must run on its own."""
    configs = {_config(f) for f in files}
    if len(files) < 2 or len(configs) > 1:
        return None
    if any(ALONE.search(f.read_text(encoding="utf-8")) for f in files):
        return None
    where = Path("build/bundle") / hashlib.sha256("\n".join(map(str, files)).encode()).hexdigest()[:12]
    lines = ["import 'package:flutter_test/flutter_test.dart';"]
    lines += [f"import '{os.path.relpath(f, where)}' as t{n};" for n, f in enumerate(files)]
    start, end = "void main() {", "}"
    if config := configs.pop():  # flutter looks for it above the generated file, where there is none
        lines.append(f"import '{os.path.relpath(config, where)}' as config;")
        start, end = "Future<void> main() => config.testExecutable(() {", "});"
    lines += ["", start, *(f"  group('{f}', t{n}.main);" for n, f in enumerate(files)), end, ""]
    where.mkdir(parents=True, exist_ok=True)
    (where / "all_test.dart").write_text("\n".join(lines), encoding="utf-8")
    return where / "all_test.dart"


def _claim(count: int) -> list[int]:
    """Return the numbers of `count` build dirs that no run of this package uses, held while this process lives.

    Two one-compile runs that shared a build dir wrote their compiled tests to the same file: kartka's shards
    failed or hung.
    """
    Path("build").mkdir(exist_ok=True)
    mine: list[int] = []
    for number in itertools.count():
        lock = os.open(f"build/part{number}.lock", os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(lock)
            continue
        os.set_inheritable(lock, True)  # (the plain command replaces this process and keeps it)
        mine.append(number)
        if len(mine) == count:
            break
    return mine


def _settings(part: int) -> dict[str, str]:
    """Return the env for build dir `part`: flutter's own settings with that dir in them (0: the usual one)."""
    if not part:
        return dict(os.environ)
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config/flutter")
    try:
        settings = json.loads((config / "settings").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    build = Path("build") / f"part{part}"
    build.mkdir(parents=True, exist_ok=True)
    (build / "settings").write_text(json.dumps({**settings, "build-dir": str(build)}), encoding="utf-8")
    return {**os.environ, "XDG_CONFIG_HOME": str(build.absolute())}


def _stale() -> bool:
    """Return whether `pub get` is due: the parts must not all run it at once."""
    config = Path(".dart_tool/package_config.json")
    if not config.exists():
        return True
    made = config.stat().st_mtime
    return any(p.exists() and p.stat().st_mtime > made for p in (Path("pubspec.yaml"), Path("pubspec.lock")))


def _report(texts: list[str], codes: list[int]) -> int:
    """Print each part's output and one closing line for all; return the exit code for all."""
    passed = skipped = failed = 0
    for text in texts:
        kept = []
        for line in text.splitlines():
            if end := END.match(line):
                counts = [int(n or 0) for n in end.groups()]
                passed, skipped, failed = passed + counts[0], skipped + counts[1], failed + counts[2]
            else:
                kept.append(line)
        if kept:
            print("\n".join(kept))
    ran = [c for c in codes if c != NO_TESTS]
    code = next((c for c in ran if c), 0) if ran else NO_TESTS
    verdict = "All tests passed!" if not code else "Some tests failed." if ran else "No tests ran."
    counts_ = f"+{passed}" + (f" ~{skipped}" if skipped else "") + (f" -{failed}" if failed else "")
    print(f"{counts_}: {verdict} ({len(codes)} flutter runs side by side)", flush=True)
    return code


def room(cgroup: str | None = None) -> int:
    """Return the MB a build may use: the PC's available memory, or less under a nearer cgroup cap.

    As `room` in buildlock_room.sh, plus the call's own cap. `cgroup`: by default this process's own.
    """
    if pinned := os.environ.get(ROOM_VAR):
        return int(Path(pinned).read_text(encoding="utf-8"))
    info = Path("/proc/meminfo").read_text(encoding="utf-8")
    free = int(info.split("MemAvailable:")[1].split()[0]) >> 10
    if cgroup is None:
        lines = Path("/proc/self/cgroup").read_text(encoding="utf-8").splitlines()
        cgroup = next((line[3:] for line in lines if line.startswith("0::")), "/")
    at = CGROUPS / cgroup.strip("/")
    while at != CGROUPS:
        try:
            cap = int((at / "memory.max").read_text(encoding="utf-8"))  # "max": no cap here
            used = int((at / "memory.current").read_text(encoding="utf-8"))
            stat = dict(line.split() for line in (at / "memory.stat").read_text(encoding="utf-8").splitlines())
            used -= int(stat["inactive_file"]) + int(stat["slab_reclaimable"])
            free = min(free, (cap - used) >> 20)
        except (OSError, ValueError):
            pass
        at = at.parent
    return free


def _beside(name: str) -> dict[str, Any]:
    """Return what the script `name` beside this one defines: `python3 -I` cannot import it."""
    return runpy.run_path(str(Path(__file__).with_name(name)))


def main(command: list[str]) -> int:
    """Run `command` in parts when it has enough files, as one program each for coverage, else as it is."""
    at = command.index("test") + 1
    split = _split(command[at:])
    slow = SLOW_FILES.search(_asked())
    coverage = any(word.startswith("--coverage") for word in command[at:])
    bundled = coverage and not UNBUNDLED.search(_asked())
    parts = min(MAX_PARTS, len(split[1]) // (int(slow[1]) if slow else FILES_PER_PART)) if split else 0
    if any(word.startswith(("--branch-coverage", "--merge-coverage")) for word in command[at:]):
        parts = 0  # flutter_lcov.py knows line counts only
    if parts > 2:  # two at least: one run of a big suite takes longer than a card's 60 s
        parts = min(parts, max(2, min(room(), int(os.environ.get(SHARE_VAR) or 1 << 20)) // PART_MB))
    if bundled:
        one = _bundle(split[1]) if split else None
        if split is None or one is None or parts < 2:
            os.execvp(command[0], [*command[:at], *split[0], str(one)] if split and one else command)
    if split is None or parts < 2:
        os.execvpe(command[0], command, _settings(_claim(1)[0]))
    rest, files = split
    if "--no-pub" not in rest and _stale():
        got = subprocess.run([*command[: at - 1], "pub", "get"], check=False)
        if got.returncode:
            return got.returncode
    runs: list[subprocess.Popen[bytes]] = []

    def stop(number: int, _frame: object) -> None:
        for run in runs:
            run.send_signal(number)
        sys.exit(128 + number)

    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, stop)
    with tempfile.TemporaryDirectory(prefix="flutter-parts-") as tmp:
        outs = [Path(tmp) / str(part) for part in range(parts)]
        builds = _claim(parts)
        dirs = [Path(f"build/part{n}" if n else "build") for n in builds]
        seeds = _beside(WARM)["Seeds"](dirs, rest, coverage=coverage)
        for out, build, dealt in zip(outs, builds, _share(files, parts), strict=True):
            share = [str(f) for f in dealt]
            if bundled:
                share = [str(_bundle(dealt) or dealt[0])]
            if coverage:  # (the last path wins)
                share.insert(0, f"--coverage-path={out}.info")
            with out.open("wb") as sink:
                runs.append(
                    subprocess.Popen(
                        # One at a time (the last width wins): the files of a part share one thread anyway,
                        # and a test that waits a fixed real time only starves beside others.
                        [*command[:at], *rest, "--concurrency=1", *share],
                        stdin=subprocess.DEVNULL,
                        stdout=sink,
                        stderr=subprocess.STDOUT,
                        env=_settings(build),
                    )
                )
        seeds.start()
        codes = [run.wait() for run in runs]
        if written := [info for out in outs if (info := out.with_suffix(".info")).exists()]:
            lcov = _beside(LCOV)
            lcov["add_up"](written, lcov["asked"](rest))
        texts = [out.read_text(encoding="utf-8", errors="replace") for out in outs]
        seeds.finish(codes, texts)
        return _report(texts, codes)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
