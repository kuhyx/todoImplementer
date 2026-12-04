"""`make test` in shards: each is one call under 60 s; together they run every test file once (T2416)."""

import runpy
import sys
from pathlib import Path

import pytest
import test_shard


def _tree(tmp_path: Path) -> Path:
    sizes = {"tests/a/test_big.py": 900, "tests/test_mid.py": 500, "tests/b/test_s1.py": 100}
    sizes |= {"tests/b/test_s2.py": 90, "tests/b/helper.py": 5000, "tests/c/conftest.py": 10}
    for rel, size in sizes.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x" * size)
    return tmp_path


def test_t2416_the_shards_split_every_test_file_once_by_size(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    shards = [test_shard.files(root, k, 2, {}) for k in (1, 2)]
    assert shards == [
        ["tests/a/test_big.py"],
        ["tests/b/test_s1.py", "tests/b/test_s2.py", "tests/test_mid.py"],
    ]


@pytest.mark.parametrize("argv", [["0", "2"], ["3", "2"], ["1"], ["x", "2"]])
def test_t2416_a_bad_shard_number_exits_2(argv: list[str]) -> None:
    assert test_shard.main(argv) == 2


def test_t2645_recorded_seconds_beat_size(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    slow = {
        "tests/b/test_s1.py": 50.0,
        "tests/a/test_big.py": 1.0,
        "tests/test_mid.py": 1.0,
        "tests/b/test_s2.py": 1.0,
    }
    shards = [test_shard.files(root, k, 2, slow) for k in (1, 2)]
    assert shards == [
        ["tests/b/test_s1.py"],
        ["tests/a/test_big.py", "tests/b/test_s2.py", "tests/test_mid.py"],
    ]
    assert sorted(f for s in shards for f in s) == sorted(
        f for k in (1, 2) for f in test_shard.files(root, k, 2, {})
    )


def test_t2645_a_file_not_recorded_weighs_its_size_at_the_recorded_rate(tmp_path: Path) -> None:
    root = _tree(tmp_path)  # test_big 900 B, test_mid 500 B, s1 100 B, s2 90 B
    seen = {"tests/a/test_big.py": 9.0}  # 0.01 s per byte: test_mid 5 s, s1 1 s, s2 0.9 s
    shards = [test_shard.files(root, k, 2, seen) for k in (1, 2)]
    assert shards == [
        ["tests/a/test_big.py"],
        ["tests/b/test_s1.py", "tests/b/test_s2.py", "tests/test_mid.py"],
    ]


def test_t2645_record_merges_and_survives_a_bad_file(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "d.json"
    assert test_shard.load_durations(path) == {}
    path.parent.mkdir()
    path.write_text("not json")
    assert test_shard.load_durations(path) == {}
    test_shard.record({"a.py": 1.23456}, path)
    test_shard.record({"b.py": 2.0, "a.py": 3.0}, path)
    assert test_shard.load_durations(path) == {"a.py": 3.0, "b.py": 2.0}
    path.write_text("[1]")
    assert test_shard.load_durations(path) == {}


def test_t2645_record_ignores_an_unwritable_dir(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")
    test_shard.record({"a.py": 1.0}, blocker / "d.json")
    assert test_shard.load_durations(blocker / "d.json") == {}


def test_t2416_main_prints_the_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(test_shard.DURATIONS_VAR, str(tmp_path / "none.json"))
    monkeypatch.chdir(_tree(tmp_path))
    monkeypatch.setattr(sys, "argv", ["test_shard.py", "1", "2"])
    with pytest.raises(SystemExit) as done:
        runpy.run_path(test_shard.__file__, run_name="__main__")
    assert (done.value.code, capsys.readouterr().out) == (0, "tests/a/test_big.py\n")
