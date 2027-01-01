"""A step gets the library the system's Chromium misses, from pacman's cache, and nothing else."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from runnerfakes import Env
from todoimpl.board.state import run_root
from todoimpl.nolimit import lentlibs, steps


def _package(folder: Path, name: str, library: str, age: int) -> None:
    """Make a package with `library` as Arch does: the name is a link to the file with the full version."""
    tree = folder / f"tree-{name}"
    (tree / "usr/lib").mkdir(parents=True)
    (tree / "usr/lib" / f"{library}.0.0").write_text(f"code of {name}")
    (tree / "usr/lib" / library).symlink_to(f"{library}.0.0")
    package = folder / f"{name}-x86_64.pkg.tar.gz"
    subprocess.run(["tar", "-czf", str(package), "-C", str(tree), "usr"], check=True)
    package.with_name(package.name + ".sig").write_text("signature")
    os.utime(package, (age, age))


@pytest.fixture
def broken(world: Env, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Give Chromium a missing library; return the package cache."""
    bin_, browser, cache = world.tmp / "ldd-bin", world.tmp / "chromium", world.tmp / "pkg"
    bin_.mkdir()
    cache.mkdir()
    browser.write_text("x")
    (bin_ / "ldd").write_text("#!/bin/sh\nprintf '\\tlibc.so.6 => /usr/lib/libc.so.6 (0x1)\\n\\tlibutf.so.37 => not found\\n'\n")
    (bin_ / "ldd").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}")
    monkeypatch.delenv("LD_LIBRARY_PATH", raising=False)
    monkeypatch.setattr(lentlibs, "BROWSER", browser)
    monkeypatch.setattr(lentlibs, "PACKAGES", cache)
    return cache


def test_c2960fde_a_step_finds_the_library_chromium_misses(world: Env, broken: Path) -> None:
    # live 2026-12-31: simdutf 9.5.0 took libsimdutf.so.37 away, and mpv-watch-tracker's window tests went red
    _package(broken, "utf-9.3.0-1", "libutf.so.37", 1)
    _package(broken, "utf-9.3.3-1", "libutf.so.37", 2)
    _package(broken, "utf-9.5.0-1", "libutf.so.38", 3)
    done = steps.run("gate", 'cat "$LD_LIBRARY_PATH/libutf.so.37"', world.tmp)
    assert done.tail == "code of utf-9.3.3-1"
    lent = run_root() / "lent-libs"
    assert [p.name for p in lent.iterdir()] == ["libutf.so.37"]  # that file alone: no other program sees a change
    for package in broken.glob("*.pkg.tar.gz"):
        package.unlink()
    assert lentlibs.env() == {"LD_LIBRARY_PATH": str(lent)}  # kept when pacman's cache is cleaned


def test_nothing_is_lent_when_nothing_is_missing_or_it_is_nowhere(
    world: Env, broken: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _package(broken, "utf-9.5.0-1", "libutf.so.38", 3)
    assert lentlibs.env() == {}  # in no package: the step goes red and says so
    monkeypatch.setattr(lentlibs, "BROWSER", Path("/bin/sh"))
    (world.tmp / "ldd-bin" / "ldd").unlink()  # the real ldd
    assert lentlibs.env() == {}
    assert "LD_LIBRARY_PATH" not in steps.step_env()
