"""A `flutter test` that compiles each file on its own writes its temp files to RAM, not to the drive (d2c43923).

2026-12-29: such runs wrote 14 to 17 GB each in 25 s. The drive then did 50 MB/s, and every build waited for it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock

# Says which TMPDIR it got and whether that is a dir, and leaves a file there as a killed compiler would.
FAKE = (
    '#!/bin/bash\n[[ -d "$TMPDIR" ]] && echo x > "$TMPDIR/left.dill"\n'
    'echo "$TMPDIR" > "$PROBE_LOG"\necho "$*" > "$PROBE_LOG.args"\nexit "${FAKE_CODE:-0}"\n'
)


@pytest.fixture
def ram(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a stand-in for /dev/shm, with a fake flutter first on PATH after the shims and a disk TMPDIR."""
    for name in ("ram", "disk", "fakebin", "package"):
        (tmp_path / name).mkdir()
    for tool in ("flutter", "fvm"):
        executable(tmp_path / "fakebin" / tool, FAKE)
    shims = buildlock.ensure(buildlock.root())
    monkeypatch.setenv("TODOIMPL_BUILD_RAM", str(tmp_path / "ram"))
    monkeypatch.setenv("TMPDIR", str(tmp_path / "disk"))
    monkeypatch.setenv("PROBE_LOG", str(tmp_path / "log"))
    monkeypatch.setenv("PATH", f"{shims}:{tmp_path / 'fakebin'}:{os.environ['PATH']}")
    monkeypatch.setenv("TODOIMPL_BUILD_CGROUP_ROOT", str(tmp_path / "fs"))
    monkeypatch.setenv("TODOIMPL_BUILD_CGROUP_FILE", str(tmp_path / "group"))
    (tmp_path / "group").write_text("0::/user.slice/a.scope\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path / "package")
    return tmp_path / "ram"


def _tmpdir(ram: Path, *argv: str, code: int = 0) -> Path:
    done = subprocess.run(argv, check=False, capture_output=True, timeout=30)
    assert done.returncode == code, done.stderr
    return Path((ram.parent / "log").read_text(encoding="utf-8").strip())


@pytest.mark.parametrize(
    "argv",
    [
        ("flutter", "test"),
        ("fvm", "flutter", "test", "test/a_test.dart"),
        ("flutter", "test", "--coverage"),
    ],
)
def test_a_plain_test_run_gets_a_folder_in_ram(ram: Path, argv: tuple[str, ...]) -> None:
    assert _tmpdir(ram, *argv).parent == ram


@pytest.mark.skipif("/gatecap.slice/" in Path("/proc/self/cgroup").read_text(), reason="the hook runs the tool itself")
@pytest.mark.parametrize("code", [0, 3])
def test_the_folder_goes_with_the_run_and_the_exit_code_stays(
    ram: Path, monkeypatch: pytest.MonkeyPatch, code: int
) -> None:
    monkeypatch.setenv("FAKE_CODE", str(code))
    assert _tmpdir(ram, "flutter", "test", code=code).parent == ram
    assert list(ram.iterdir()) == []


def test_other_commands_and_the_one_compile_mode_keep_the_disk(ram: Path) -> None:
    disk = ram.parent / "disk"
    assert _tmpdir(ram, "flutter", "build", "apk") == disk
    Path("dart_test.yaml").write_text("# buildlock: one-compile\n", encoding="utf-8")
    lib = buildlock.root() / "flutter_parts.py"
    lib.unlink()  # the fake flutter is enough here
    assert _tmpdir(ram, "flutter", "test") == disk


@pytest.mark.parametrize("why", ["little memory", "no ram disk", "off"])
def test_a_run_keeps_the_disk_when_ram_will_not_do(ram: Path, monkeypatch: pytest.MonkeyPatch, why: str) -> None:
    if why == "little memory":
        Path(os.environ["TODOIMPL_BUILD_ROOM_FILE"]).write_text("5000\n", encoding="utf-8")
    elif why == "no ram disk":
        shutil.rmtree(ram)
    else:
        monkeypatch.setenv("TODOIMPL_BUILD_RAM", "")
    assert _tmpdir(ram, "flutter", "test") == ram.parent / "disk"


SCOPE = "capped.slice/capped-5e55.slice/capped-7-1.scope"  # as capped.sh names them


def _capped(ram: Path, scope: tuple[int, int] = (2048, 20), session: tuple[int, int] = (2048, 20)) -> None:
    """Put the run in a capped.sh scope: (the cap, what is used that cannot be dropped) in MB, of it and its slice."""
    (ram.parent / "group").write_text(f"0::/{SCOPE}\n", encoding="utf-8")
    group = ram.parent / "fs" / SCOPE
    group.mkdir(parents=True)
    for folder, (cap, used) in ((group, scope), (group.parent, session)):
        (folder / "memory.max").write_text(f"{cap << 20}\n", encoding="utf-8")
        stat = f"anon {used // 2 << 20}\nfile {cap << 20}\nshmem {(used - used // 2) << 20}\n"  # files count as free
        (folder / "memory.stat").write_text(stat, encoding="utf-8")


def _args(ram: Path) -> str:
    return (ram.parent / "log.args").read_text(encoding="utf-8").strip()


def test_one_file_in_a_capped_scope_goes_to_ram(ram: Path) -> None:
    _capped(ram)
    assert _tmpdir(ram, "flutter", "test", "test/a_test.dart").parent == ram
    assert _args(ram) == "test --concurrency=4 test/a_test.dart"


def test_many_files_in_a_capped_scope_go_to_ram_two_at_a_time(ram: Path) -> None:
    _capped(ram)
    assert _tmpdir(ram, "flutter", "test").parent == ram
    assert _args(ram) == "test --concurrency=2"


def test_a_scope_with_more_room_keeps_the_width(ram: Path) -> None:
    _capped(ram, (4096, 20), (4096, 20))
    assert _tmpdir(ram, "flutter", "test").parent == ram
    assert _args(ram) == "test --concurrency=4"


def test_a_width_of_the_callers_own_stays_and_keeps_the_disk(ram: Path) -> None:
    _capped(ram)
    assert _tmpdir(ram, "flutter", "test", "--concurrency=6") == ram.parent / "disk"
    assert _args(ram) == "test --concurrency=6"


@pytest.mark.parametrize("full", ["scope", "session"])
def test_a_capped_run_with_little_room_keeps_the_disk(ram: Path, full: str) -> None:
    """A run over the cap is killed, so another run of the same session counts too."""
    _capped(ram, **{full: (2048, 400)})
    assert _tmpdir(ram, "flutter", "test", "test/a_test.dart") == ram.parent / "disk"
    assert _args(ram) == "test --concurrency=4 test/a_test.dart"


def test_a_capped_run_keeps_the_disk_when_nobody_says_its_cap(ram: Path) -> None:
    (ram.parent / "group").write_text(f"0::/{SCOPE}\n", encoding="utf-8")
    assert _tmpdir(ram, "flutter", "test", "test/a_test.dart") == ram.parent / "disk"
