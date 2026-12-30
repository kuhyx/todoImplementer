"""Show a repo and its pub packages to `flutter` at paths that are the same in every worktree and for every version.

The compiler throws a whole seed (flutter_warm.py) away when one package lies at another path than when the seed was
made: in another worktree, or after a dependency moved. So each part of kartka's suite compiled everything again,
9 s of CPU for a file that takes 0.9 s from a seed, and the suite took over 60 s (1b05a45d, 2026-12-26).

`flutter_view.py FLUTTER ARGS...` runs that command where `flutter-view/repo` beside this file is the repo it was
started in and `flutter-view/packages/<name>` each package from elsewhere, with a package list that names those paths.
Only that command sees them: they are mounts in a namespace of its own, which needs no rights. Everything else stays
where it is. The compiler compares a seed's files with the ones on the disk by content, so what differs is built again.

Standard library only, like flutter_parts.py.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

VIEW = "flutter-view"
CONFIG = Path(".dart_tool/package_config.json")
ENGINE = "bin/cache/artifacts/engine/linux-x64"
CACHE_UP = 3  # from the tester: linux-x64, engine, artifacts, then `bin/cache`
TESTERS = "TODOIMPL_TESTER_SHARES"  # set: flutter_testers.py stands in for the tester
BIND, REC = 4096, 16384  # <sys/mount.h>


class View:
    """What a `flutter` started in the current folder gets to see."""

    def __init__(self) -> None:
        """Lay it out; OSError, ValueError or LookupError when this package has no full config or lies in no repo."""
        self.top = Path(__file__).resolve().with_name(VIEW)
        here = Path.cwd()
        self.repo = next((d for d in (here, *here.parents) if (d / ".git").exists()), None)
        if self.repo is None:
            raise LookupError("no repo")
        self.here = self.top / "repo" / here.relative_to(self.repo)
        self.config: dict[str, Any] = json.loads(CONFIG.read_text(encoding="utf-8"))
        sdk = f"{self.config['flutterRoot'].rstrip('/')}/"
        self.packages: dict[str, Path] = {}  # from outside the repo
        for package in self.config["packages"]:
            if package["rootUri"].startswith(sdk):
                continue  # (its version is part of the seed's key)
            # (an absolute path stays as it is)
            real = Path(os.path.normpath(here / CONFIG.parent / unquote(urlparse(package["rootUri"]).path)))
            if real.is_relative_to(self.repo):
                seen = self.top / "repo" / real.relative_to(self.repo)
            else:
                seen = self.top / "packages" / package["name"]
                self.packages[package["name"]] = real
            package["rootUri"] = seen.as_uri()

    def works(self) -> bool:
        """Return whether this PC lets a plain user do that."""
        return not subprocess.run([*self.before(), "true"], check=False, capture_output=True).returncode

    @staticmethod
    def before() -> list[str]:
        """Return the words that go before a command to run it in the view."""
        return [sys.executable, "-IS", str(Path(__file__).resolve())]

    def enter(self) -> None:
        """Move this process, and what it starts, into the view."""
        self.top.mkdir(exist_ok=True)
        user, group = os.getuid(), os.getgid()
        os.unshare(os.CLONE_NEWUSER | os.CLONE_NEWNS)
        for name, text in (("setgroups", "deny"), ("uid_map", f"{user} {user} 1"), ("gid_map", f"{group} {group} 1")):
            Path("/proc/self", name).write_text(text, encoding="utf-8")
        _mount("tmpfs", self.top, "tmpfs", 0)
        (self.top / "repo").mkdir()
        _mount(self.repo, self.top / "repo", None, BIND | REC)
        (self.top / "packages").mkdir()
        for name, real in self.packages.items():
            (self.top / "packages" / name).symlink_to(real)
        listed = self.top / CONFIG.name
        listed.write_text(json.dumps(self.config), encoding="utf-8")
        made = CONFIG.stat()
        os.utime(listed, ns=(made.st_atime_ns, made.st_mtime_ns))  # flutter runs `pub get` by its age
        _mount(listed, self.here / CONFIG, None, BIND)
        if TESTERS in os.environ:
            self._stand_in()
        os.chdir(self.here)
        os.environ["PWD"] = str(self.here)

    def tester(self) -> Path:
        """Return where flutter looks for its tester."""
        return Path(unquote(urlparse(self.config["flutterRoot"]).path), ENGINE, "flutter_tester")

    def _stand_in(self) -> None:
        """Put flutter_testers.py where the tester is, which it finds under `sdk`."""
        tester = self.tester()
        # The real tester, in a folder that lies as deep as the SDK's `bin/cache`: a test finds the SDK's fonts by
        # walking up from the tester it runs in (`Platform.resolvedExecutable`).
        cache = self.top / "sdk/bin/cache"
        cache.mkdir(parents=True)
        _mount(tester.parents[CACHE_UP], cache, None, BIND | REC)
        stub = self.top / tester.name
        script = Path(__file__).resolve().with_name("flutter_testers.py")
        stub.write_text(f"#!/bin/sh\nexec '{sys.executable}' -IS '{script}' \"$@\"\n", encoding="utf-8")
        stub.chmod(0o755)
        _mount(stub, tester, None, BIND)

    def real(self, text: str) -> str:
        """Put the real paths back into what a command in the view printed."""
        text = text.replace(str(self.top / "repo"), str(self.repo))
        inside = re.compile(rf"(?:{re.escape(str(self.top))}/|(?:\.\./)+)packages/(\w+)")  # (an error's is relative)
        return inside.sub(lambda m: str(self.packages.get(m[1], m[0])), text)


def view() -> View | None:
    """Return what a `flutter` started here can see; None when there can be no view: it then compiles everything."""
    try:
        found = View()
    except (OSError, ValueError, LookupError, AttributeError):
        return None
    return found if found.works() else None


def _mount(source: object, target: Path, kind: str | None, flags: int) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.mount(os.fsencode(str(source)), os.fsencode(target), kind and kind.encode(), ctypes.c_ulong(flags), None):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(target))


if __name__ == "__main__":
    View().enter()
    os.execvp(sys.argv[1], sys.argv[1:])
