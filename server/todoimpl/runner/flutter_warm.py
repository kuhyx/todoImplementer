"""Start the parts of a big `flutter test` from the packages that an earlier green run compiled.

Each part compiles the whole program: flutter, every pub package, the repo's own files. Four compilers side by
side took 19-20 s for that in kartka, and 5-6 s from a seed (1b05a45d, 2026-12-24). A seed is the compiled program
(`.dill`) of a green run. flutter tells its compiler to start from `<build dir>/<hash>.cache.dill.track.dill` and
goes on without it when there is none; in one-compile mode nothing ever writes that file, and a new worktree has
none in either mode. So this keeps one per package and set of pub packages, next to the wrapper.

The compiler builds a file of the seed again only when it is newer than the seed. Pub packages never change in
place, and their folders are part of the key. The repo's own files do change, so a seed is always put down as
older than the oldest of them: they are all built again. `<hash>` covers flutter's version and the
`--dart-define`s; only flutter can say it, so it is read off the running compiler's command line.

Standard library only, like flutter_parts.py, which loads it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

STORE = "flutter-seeds"
# Seeds, by last use, about 110 MB each. A repo has one per mode (the faster one or not) and pubspec version: with 8 kept,
# ten repos pushed each other's out and compiled everything again (dc295de0).
KEPT = 24
LOOK = 0.5  # seconds between two looks at the running compilers
FLAG = "--initialize-from-dill"
OWN_PROGRAM = "isolate_spawning_tester/child_test_isolate_spawner.dill"  # what a one-compile run builds
PRUNED = {"build", ".git", "node_modules"}  # (flutter writes what it needs in build/ anew for each run)
COMPILED = ("--dart-define", "-D", "--flavor", "--enable-experiment")  # options that change the program
BROKEN = re.compile(
    r"Compilation failed|compiler (?:has )?(?:crashed|terminated|exited)|Unhandled exception|\.dart:\d+:\d+: Error: "
)


def _key(rest: list[str], *, fast: bool) -> tuple[str, list[Path]] | None:
    """Return the name of this run's seed, and the folders whose files may change in place; None when unsure."""
    try:
        config = json.loads(Path(".dart_tool/package_config.json").read_text(encoding="utf-8"))
        fixed = tuple(f"{config[where].rstrip('/')}/" for where in ("pubCache", "flutterRoot"))
        roots = {p["name"]: p["rootUri"] for p in config["packages"]}
        pubspec = Path("pubspec.yaml").read_text(encoding="utf-8")
    except (OSError, ValueError, LookupError, AttributeError):
        return None
    kept = sorted((name, root) for name, root in roots.items() if root.startswith(fixed))
    own = [root for root in roots.values() if not root.startswith(fixed)]
    named = re.findall(r"^(?:name|version):.*$", pubspec, re.MULTILINE)
    options = [
        f"{w} {after}" for w, after in zip(rest, [*rest[1:], ""], strict=True) if w.startswith(COMPILED)
    ]
    text = json.dumps([not fast, named, options, config.get("flutterVersion"), kept])
    dirs = [
        Path(".dart_tool") / unquote(urlparse(root).path) for root in own
    ]  # (an absolute one stays as it is)
    return hashlib.sha256(text.encode()).hexdigest()[:20], [Path(), *dirs]


def _oldest(dirs: list[Path]) -> float:
    """Return when the least recently written Dart file under `dirs` was written."""
    found = time.time()
    for top in {d.resolve() for d in dirs}:
        for at, inner, files in os.walk(top):
            inner[:] = [d for d in inner if d not in PRUNED]
            for name in files:
                if name.endswith(".dart"):
                    found = min(found, (Path(at) / name).lstat().st_mtime)
    return found


class Seeds(threading.Thread):
    """The seed of one run in parts: put down before it, looked up while it compiles, kept after it."""

    def __init__(self, builds: list[Path], rest: list[str], *, fast: bool) -> None:
        """Put the seed, if there is one, into each of the parts' build dirs `builds`."""
        super().__init__(daemon=True)
        self.began = time.time()
        self.builds = builds
        self.fast = fast  # --experimental-faster-testing
        self.name = ""  # of flutter's file
        self.put: list[Path] = []
        self.home: Path | None = None
        if (found := _key(rest, fast=fast)) is None:
            return
        self.home = Path(__file__).parent / STORE / found[0]
        seed = next(iter(self.home.glob("*.dill")), None)
        if seed is None:
            return
        try:
            when = min(seed.stat().st_mtime, _oldest(found[1]) - 1)
            os.utime(self.home)
            for build in builds:
                self._copy(seed, self._at(build, seed.name), when)
        except OSError:  # another run dropped it, or a full disk: this one compiles everything
            self._clear()

    def _at(self, build: Path, name: str) -> Path:
        return (build if self.fast else build / "test_cache" / build) / name

    def _copy(self, source: Path, to: Path, when: float) -> None:
        if to.exists():
            return  # flutter's own
        to.parent.mkdir(parents=True, exist_ok=True)
        half = to.with_suffix(f".{os.getpid()}")
        try:
            shutil.copyfile(source, half)
            os.utime(half, (when, when))
            half.replace(to)
        finally:
            half.unlink(missing_ok=True)
        if to.parent != self.home:
            self.put.append(to)

    def _clear(self) -> None:
        """Take back the copies this run put down (flutter may have written its own over one)."""
        for path in self.put:
            if path.exists() and path.stat().st_mtime < self.began:
                path.unlink()

    def run(self) -> None:
        """Look for this run's compilers until one names its seed."""
        # (a `flutter run` looks in `build`, where the first part of a faster run has its seed too)
        ours = {str(self._at(build, "")) for build in self.builds[self.fast :]}
        while self.home and not self.name:
            time.sleep(LOOK)
            for process in Path("/proc").glob("[0-9]*"):
                try:
                    words = (process / "cmdline").read_bytes().decode(errors="replace").split("\0")
                    if FLAG not in words or (process / "cwd").readlink() != Path.cwd():
                        continue
                except OSError:  # it ended, or it is another user's
                    continue
                seed = Path(words[words.index(FLAG) + 1])
                if os.path.relpath(seed.parent) in ours:
                    self.name = seed.name

    def finish(self, codes: list[int], texts: list[str]) -> None:
        """Keep the program of a green run as the next seed; drop the seed of a run that did not compile."""
        try:
            if self.home and any(codes) and any(BROKEN.search(text) for text in texts):
                shutil.rmtree(self.home, ignore_errors=True)
            elif self.home and self.name and not any(codes) and not (self.home / self.name).exists():
                made = [b / OWN_PROGRAM if self.fast else self._at(b, self.name) for b in self.builds]
                biggest = max((m for m in made if m.exists()), key=lambda m: m.stat().st_size, default=None)
                if biggest:
                    old = list(self.home.glob("*.dill"))
                    self._copy(biggest, self.home / self.name, self.began)
                    for path in old:
                        path.unlink(missing_ok=True)
                    homes = sorted(self.home.parent.iterdir(), key=lambda h: -h.stat().st_mtime)
                    for unused in homes[KEPT:]:
                        shutil.rmtree(unused, ignore_errors=True)
            self._clear()
        except OSError:
            pass  # a full disk: the tests are done, and the next run compiles everything
