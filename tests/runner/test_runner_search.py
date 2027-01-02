"""A search through the whole disk skips junk, waits for a place and says what it left out (d2c43923)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from todoimpl.runner import buildlock, dartside, search

SCRIPT = Path(search.__file__)
FILES = ("src/a/x.txt", "src/a/build/x.txt", "src/a/node_modules/m/x.txt", "src/a/.git/x.txt", ".cache/c/x.txt")


@pytest.fixture
def home(tmp_path: Path) -> Path:
    for name in FILES:
        path = tmp_path / "home" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("needle\n")
    (tmp_path / "root").mkdir()
    return tmp_path / "home"


def env(home: Path, **more: str) -> dict[str, str]:
    kept = {key: value for key, value in os.environ.items() if key not in {search.NESTED, search.ERR}}
    return kept | {"HOME": str(home), "TODOIMPL_BUILD_ROOT": str(home.parent / "root")} | more


def run(home: Path, *args: str, **more: str) -> tuple[set[str], str]:
    done = subprocess.run(
        [sys.executable, "-S", "-s", SCRIPT, *args], env=env(home, **more), capture_output=True, text=True, timeout=20
    )
    return {line.removeprefix(f"{home}/") for line in done.stdout.splitlines()}, done.stderr


FOUND = {"src/a/x.txt"}


@pytest.mark.parametrize(
    ("args", "found"),
    [
        (["-name", "x.txt"], FOUND),
        (["-name", "x.txt", "-print"], FOUND),
        (["-type", "f", "-o", "-name", "nothing"], FOUND),
        (["-maxdepth", "5", "-name", "x.txt"], FOUND),
        (["-name", "x.txt", "-not", "-path", "*/build/*"], FOUND),
        (["-path", "*/build/*", "-name", "x.txt"], {"src/a/build/x.txt"}),
        (["-type", "d", "-name", "node_modules"], {"src/a/node_modules"}),
        (["-type", "f", "-name", "x.txt", "-exec", "echo", "{}", ";"], FOUND),
    ],
)
def test_find_from_home_leaves_the_junk_out_but_not_what_it_asks_for(home: Path, args: list[str], found: set[str]) -> None:
    assert run(home, "find", str(home), *args)[0] == found


def test_a_start_folder_is_never_junk_itself(home: Path) -> None:
    assert run(home, "find", f"{home}/.cache", "-name", "x.txt")[0] == {".cache/c/x.txt"}


def test_a_narrow_or_nested_or_deleting_find_is_left_as_it_is(home: Path) -> None:
    names = [str(home), "-name", "x.txt"]
    assert len(run(home, "find", f"{home}/src/a", *names[1:])[0]) == 4
    assert len(run(home, "find", *names, **{search.NESTED: "1"})[0]) == len(FILES)
    run(home, "find", *names, "-delete")
    assert not list(home.rglob("x.txt"))


@pytest.mark.parametrize("flags", [["-rl"], ["-r", "-l"], ["-l", "--recursive"], ["-rlI", "--include=*.txt"], ["-rle"]])
def test_grep_from_home_leaves_the_junk_out(home: Path, flags: list[str]) -> None:
    assert run(home, "grep", *flags, "needle", str(home))[0] == FOUND


def test_a_pattern_that_looks_like_a_folder_is_no_start() -> None:
    assert not search.wide("grep", ["-n", "/", "file"])
    assert not search.wide("grep", ["-rn", "/", "server"])
    assert search.wide("grep", ["-rn", "x", "/"])
    assert not search.wide("find", ["/", "-maxdepth", "2"])


def test_a_program_file_is_looked_for_in_the_build_outputs() -> None:
    assert "build" not in search.skipped("find", ["/", "-name", "app*.apk"])
    assert "build" in search.skipped("find", ["/", "-name", "app*.txt"])


def test_the_note_reaches_the_session_when_the_errors_are_dropped(home: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.write_text("")
    command = f"{sys.executable} -S -s {SCRIPT} find {home} -name none 2>/dev/null"
    subprocess.run(["bash", "-c", command], env=env(home, **{search.ERR: str(out)}), check=True, timeout=20)
    assert "skips node_modules" in out.read_text()


def test_the_third_search_waits_and_then_runs_without_a_place(tmp_path: Path) -> None:
    held = [search.place(tmp_path, 0) for _ in range(search.SLOTS)]
    assert None not in held
    assert search.place(tmp_path, 0.3) is None
    os.close(held[0] or 0)
    again = search.place(tmp_path, 0)
    assert again is not None
    for lock in (held[1], again):
        os.close(lock or 0)


@pytest.mark.parametrize("shell", ["zsh", "bash"])
def test_the_shell_of_a_session_sends_only_wide_searches_here(home: Path, shell: str, monkeypatch: pytest.MonkeyPatch) -> None:
    if not shutil.which(shell):
        pytest.skip(f"no {shell}")
    root = home.parent / "root"
    monkeypatch.setattr(buildlock, "root", lambda: root)
    env_file = buildlock.turn_env("c-0")["CLAUDE_ENV_FILE"]
    command = f"""find() {{ echo own; command find "$@"; }}
. {env_file}
. {env_file}
find ~ -name x.txt; echo --; find ~/src/a/build -name x.txt; echo --
timeout 9 find ~ -name x.txt; echo --; grep -rl needle ~; echo --; echo needle | grep -c needle; echo --
timeout -k 1 9 grep -rl needle ~/; echo --; cd ~/src/a; timeout 9 grep -l needle x.txt; cd ~; echo --; find src -name x.txt"""
    flags = ["-f"] if shell == "zsh" else ["--norc"]
    done = subprocess.run([shell, *flags, "-c", command], env=env(home), capture_output=True, text=True, timeout=30)
    x, built = f"{home}/src/a/x.txt", f"{home}/src/a/build/x.txt"
    assert done.stdout.split("\n") == [
        *(x, "--", "own", built, "--", x, "--", x, "--", "1", "--"),
        *(x, "--", "x.txt", "--", "src/a/x.txt", ""),
    ], done.stderr


def test_the_dart_program_runs_a_wide_search_when_it_is_built(tmp_path: Path) -> None:
    root, program = tmp_path / "root", Path.home() / dartside.BUILT / "session_tools/bundle/bin/wide_search"
    program.parent.mkdir(parents=True)
    program.touch()
    shims = buildlock.ensure(root)
    assert f"{program} {root} find" in (shims / "find").read_text()
    text = (root / buildlock.SEARCH_LIB).read_text()
    assert text.count(f"{program} {root} ") == 3
    assert "python3" not in text
