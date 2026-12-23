"""Run a big `flutter test --experimental-faster-testing` as several flutter runs side by side.

`flutter_parts.py FLUTTER ARGS...`, called by buildlock.sh for a package that asks for one compile. In that mode
one flutter_tester runs every test file on a single thread, so kartka's 516 files took 80 s however wide the run,
and a test that waits a fixed real time starved (1b05a45d). From `FILES_PER_PART` files on, each part gets its
own share of the files, its own flutter and its own build dir; below that the plain command runs, in a build
dir no other such run uses. Standard library only: buildlock.py copies this file next to the wrapper, and the
system python runs it.
"""

from __future__ import annotations

import fcntl
import itertools
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

FILES_PER_PART = 100
MAX_PARTS = 4  # as many testers as `flutter test` gets otherwise (TEST_JOBS)
NO_TESTS = 79  # package:test's exit code when a filter matches nothing
# Options whose value is the next word, so `--name test` is no path.
VALUED = frozenset(
    "--name --plain-name --tags -t --exclude-tags -x --timeout --reporter -r --concurrency -j --dart-define -D"
    " --dart-define-from-file --flavor --test-randomize-ordering-seed".split()
)
# One run only: what it writes, or how it picks tests, cannot be put together from parts.
WHOLE = ("--file-reporter", "--total-shards", "--shard-index", "--machine", "--update-goldens", "--help", "-h")
WEB_ONLY = re.compile(r"""^@TestOn\(\s*['"](?:browser|chrome|firefox|safari|js|node)['"]\s*\)""", re.MULTILINE)
END = re.compile(
    r"^\d+:\d\d (?:\+(\d+))?(?: ~(\d+))?(?: -(\d+))?: "
    r"(?:All (?:other )?tests passed!|Some tests failed\.|All tests skipped\.|No tests ran\.)\s*$"
)


def _split(args: list[str]) -> tuple[list[str], list[Path]] | None:
    """Return `args` without the paths and the test files they mean; None when the run must stay whole."""
    rest: list[str] = []
    paths: list[Path] = []
    for before, word in zip(["", *args], args, strict=False):
        if word.startswith(WHOLE) or (word.endswith(("json", "github")) and "-r" in f"{before} {word}"):
            return None
        if word.startswith("-") or before in VALUED:
            rest.append(word)
        elif Path(word).exists():
            paths.append(Path(word))
        else:
            return None  # `a_test.dart?line=3`, a glob, a typo: flutter's to judge
    found: set[Path] = set()
    for path in paths or [p for p in [Path("test")] if p.is_dir()]:
        found.update(path.rglob("*_test.dart") if path.is_dir() else [path])
    # A browser-only file never runs here, but its dart:ui_web import floods the one compile with errors.
    return rest, sorted(f for f in found if not WEB_ONLY.search(f.read_text(encoding="utf-8")))


def _claim(count: int) -> list[int]:
    """Return the numbers of `count` build dirs that no run of this package uses, held while this process lives.

    Two one-compile runs that shared a build dir wrote their compiled tests to the same file: kartka's shards,
    three at a time, failed or hung.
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
    """Print each part's output and one closing line for all; return the exit code of the whole run."""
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


def main(command: list[str]) -> int:
    """Run `command` in parts when it has enough files, else as it is."""
    at = command.index("test") + 1
    split = _split(command[at:])
    parts = min(MAX_PARTS, len(split[1]) // FILES_PER_PART) if split else 0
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
        for part, (out, build) in enumerate(zip(outs, _claim(parts), strict=True)):
            share = [str(f) for f in files[part::parts]]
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
        codes = [run.wait() for run in runs]
        return _report([out.read_text(encoding="utf-8", errors="replace") for out in outs], codes)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
