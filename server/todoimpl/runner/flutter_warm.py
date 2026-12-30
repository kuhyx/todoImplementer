"""Start the parts of a big `flutter test` from the packages that an earlier green run compiled.

Each part compiles the whole program: flutter, every pub package, the repo's own files. Four compilers side by
side took 19-20 s for that in kartka, and 5-6 s from a seed (1b05a45d, 2026-12-24). A seed is the compiled program
(`.dill`) of a run that compiled (green, unless it has a view). flutter tells its compiler to start from `<build dir>/<hash>.cache.dill.track.dill` and
goes on without it when there is none; in one-compile mode nothing ever writes that file, and a new worktree has
none in either mode. So this keeps one per package and set of pub packages, next to the wrapper.

The compiler builds a file of the seed again only when it is newer than the seed. Pub packages never change in
place, and their folders are part of the key. The repo's own files do change, so a seed is always put down as
older than the oldest of them: they are all built again. In the faster mode flutter_view.py shows every worktree and
version at the same paths, and the compiler compares the files by content: there one seed serves them all, and a green
run makes it anew when a package has changed or after a day. `<hash>` covers flutter's version and the
`--dart-define`s; only flutter can say it, so it is read off the running compiler's command line.

Standard library only, like flutter_parts.py, which loads it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

STORE = "flutter-seeds"
# Seeds, by last use, about 110 MB each. A repo has one per mode (the faster one or not) and pubspec version: with 8 kept,
# ten repos pushed each other's out and compiled everything again (dc295de0).
KEPT = 24
DAY = 86400.0
LISTED = "packages"  # beside the faster mode's seed: which packages it was made from
LOOK = 0.5  # seconds between two looks at the running compilers
FLAG = "--initialize-from-dill"
TESTS = "isolate_spawning_tester/child_test_isolate_spawner.dill"  # what a one-compile run builds
STARTER = "isolate_spawning_tester/root_test_isolate_spawner.dill"  # flutter's own program, which starts those tests
OWN_SEED = "starter"  # its seed, beside the tests' one
GROWN = 1.02  # a program this much bigger than the seed is the next one: a run of a few files made the last one
PRUNED = {"build", ".git", "node_modules"}  # (flutter writes what it needs in build/ anew for each run)
COMPILED = ("--dart-define", "-D", "--flavor", "--enable-experiment")  # options that change the program
CRASHED = r"Compilation failed|compiler (?:has )?(?:crashed|terminated|exited)|Unhandled exception"
BROKEN = re.compile(rf"{CRASHED}|\.dart:\d+:\d+: Error: ")
# A seed that serves every worktree must outlive the type error of one: it holds none of that worktree's files unread.
BROKEN_FAST = re.compile(CRASHED)
# The end of a run whose program compiled and ran: tests passed, and some failed by themselves.
RAN = re.compile(r"\+[1-9]\d*(?: ~\d+)? -\d+: Some tests failed\.")


def _key(rest: list[str], *, fast: bool) -> tuple[str, list[Path]] | None:
    """Return the name of this run's seed, and the folders whose files may change in place; None when unsure."""
    try:
        config = json.loads(Path(".dart_tool/package_config.json").read_text(encoding="utf-8"))
        fixed = tuple(f"{config[where].rstrip('/')}/" for where in ("pubCache", "flutterRoot"))
        roots = {p["name"]: p["rootUri"] for p in config["packages"]}
        pubspec = Path("pubspec.yaml").read_text(encoding="utf-8")
    except (OSError, ValueError, LookupError, AttributeError):
        return None
    options = [
        f"{w} {after}" for w, after in zip(rest, [*rest[1:], ""], strict=True) if w.startswith(COMPILED)
    ]
    if fast:
        name = re.findall(r"^name:.*$", pubspec, re.MULTILINE)
        text = json.dumps(["faster", name, options, config.get("flutterVersion")])
        return hashlib.sha256(text.encode()).hexdigest()[:20], []
    kept = sorted((name, root) for name, root in roots.items() if root.startswith(fixed))
    own = [root for root in roots.values() if not root.startswith(fixed)]
    named = re.findall(r"^(?:name|version):.*$", pubspec, re.MULTILINE)
    text = json.dumps([True, named, options, config.get("flutterVersion"), kept])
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

    def __init__(
        self, builds: list[Path], rest: list[str], runs: list[subprocess.Popen[bytes]], *, fast: bool, view: Any = None
    ) -> None:
        """Put the seed, if there is one, into each of the parts' build dirs `builds`; `runs` gets their flutters.

        `view`: what a faster run's flutters see (flutter_view.py). None: such a run compiles everything.
        """
        super().__init__(daemon=True)
        self.began = time.time()
        self.builds = builds
        self.runs = runs
        self.fast = fast  # --experimental-faster-testing
        self.view = view
        self.before: list[str] = view.before() if view else []  # the words before their command
        self.name = ""  # of flutter's file
        self.put: list[Path] = []
        self.second: tuple[Path, Path] | None = None  # the seed of flutter's own program, and where it must be
        self.home: Path | None = None
        if (found := _key(rest, fast=fast)) is None or (fast and not view):
            return
        self.home = Path(__file__).parent / STORE / found[0]
        seed = next(iter(self.home.glob("*.dill")), None)
        if seed is None:
            return
        try:
            when = min(seed.stat().st_mtime, self.began - 1 if fast else _oldest(found[1]) - 1)
            os.utime(self.home)
            for build in builds:
                self._copy(seed, self._at(build, seed.name), when)
            if (own := self.home / OWN_SEED).exists() and len(builds) == 1:
                self._copy(own, builds[0] / OWN_SEED, when)
                self.second = builds[0] / OWN_SEED, self._at(builds[0], seed.name)
        except OSError:  # another run dropped it, or a full disk: this one compiles everything
            self._clear()

    def real(self, text: str) -> str:
        """Return what a run printed, with the real paths."""
        return self.view.real(text) if self.view else text

    def _at(self, build: Path, name: str) -> Path:
        return (build if self.fast else build / "test_cache" / build) / name

    def _copy(self, source: Path, to: Path, when: float) -> None:
        if to.exists() and to.parent != self.home:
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
                    if FLAG not in words or not self._ours(process):
                        continue
                except OSError:  # it ended, or it is another user's
                    continue
                seed = Path(words[words.index(FLAG) + 1])
                if self.view or os.path.relpath(seed.parent) in ours:
                    self.name = seed.name

    def _ours(self, process: Path) -> bool:
        if not self.view:
            return (process / "cwd").readlink() == Path.cwd()
        # (in a view every worktree is the same folder: the mounts tell them apart)
        spaces = {Path(f"/proc/{run.pid}/ns/mnt").readlink() for run in self.runs if run.poll() is None}
        return (process / "ns/mnt").readlink() in spaces - {Path("/proc/self/ns/mnt").readlink()}

    def _due(self, made: Path) -> bool:
        """Return whether `made` is the next seed: there is none, or a faster run's has aged or lacks something."""
        assert self.home
        kept = self.home / self.name
        if not kept.exists() or not self.view:
            return not kept.exists()
        listed = self.home / LISTED
        if not listed.exists() or listed.read_text(encoding="utf-8") != self._listed():
            return True
        if len(self.builds) == 1 and not (self.home / OWN_SEED).exists():
            return True
        old = kept.stat()
        return old.st_mtime < self.began - DAY or made.stat().st_size > old.st_size * GROWN

    def _ran(self, texts: list[str]) -> bool:
        return bool(self.view) and any(map(RAN.search, texts)) and not any(map(BROKEN.search, texts))

    def _listed(self) -> str:
        return json.dumps(sorted((name, str(real)) for name, real in self.view.packages.items()))

    def finish(self, codes: list[int], texts: list[str]) -> None:
        """Keep a run's program as the next seed; drop the seed of a run that did not compile.

        A run in a view may have failed tests: an app with one would else compile everything on every call.
        """
        broken = BROKEN_FAST if self.view else BROKEN
        try:
            if self.home and any(codes) and any(broken.search(text) for text in texts):
                shutil.rmtree(self.home, ignore_errors=True)
            elif self.home and self.name and (not any(codes) or self._ran(texts)):
                made = [b / TESTS if self.fast else self._at(b, self.name) for b in self.builds]
                biggest = max((m for m in made if m.exists()), key=lambda m: m.stat().st_size, default=None)
                if biggest and self._due(biggest):
                    old = [p for p in self.home.glob("*.dill") if p.name != self.name]
                    self._copy(biggest, self.home / self.name, self.began)
                    if self.view:
                        (self.home / LISTED).write_text(self._listed(), encoding="utf-8")
                        if len(self.builds) == 1:
                            self._copy(self.builds[0] / STARTER, self.home / OWN_SEED, self.began)
                    for path in old:
                        path.unlink(missing_ok=True)
                    homes = sorted(self.home.parent.iterdir(), key=lambda h: -h.stat().st_mtime)
                    for unused in homes[KEPT:]:
                        shutil.rmtree(unused, ignore_errors=True)
            self._clear()
        except OSError:
            pass  # a full disk: the tests are done, and the next run compiles everything
