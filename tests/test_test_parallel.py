"""A bare many-file pytest call gets xdist workers; a focused or caller-chosen one does not (T2644)."""

from argparse import Namespace
from pathlib import Path

import pytest
import test_parallel


def _tree(tmp_path: Path, files: int) -> Path:
    for i in range(files):
        path = tmp_path / "tests" / "d" / f"test_f{i}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
    return tmp_path


def _option(**over: object) -> Namespace:
    base: dict[str, object] = {"numprocesses": None, "dist": "no", "usepdb": False, "collectonly": False}
    base |= {"trace": False, "capture": "fd"}
    return Namespace(**(base | over))


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(test_parallel.OFF_VAR, raising=False)
    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)


def test_t2644_a_bare_run_of_many_files_gets_workers(tmp_path: Path) -> None:
    root = _tree(tmp_path, test_parallel.MIN_FILES)
    option = _option()
    assert test_parallel.apply(option, ["tests/d"], root)
    assert (option.numprocesses, option.dist) == (test_parallel.WORKERS, "worksteal")


def test_d378f404_a_run_that_stops_at_a_failure_hands_tests_out_one_by_one(tmp_path: Path) -> None:
    option = _option(maxfail=1, maxschedchunk=None)
    assert test_parallel.apply(option, ["tests/d"], _tree(tmp_path, test_parallel.MIN_FILES))
    assert (option.numprocesses, option.dist, option.maxschedchunk) == (test_parallel.WORKERS, "load", 1)


def test_t2644_no_path_means_the_whole_tests_dir(tmp_path: Path) -> None:
    assert test_parallel.wanted(_option(), [], _tree(tmp_path, test_parallel.MIN_FILES))


@pytest.mark.parametrize(
    "over",
    [
        {"numprocesses": 3},
        {"dist": "load"},
        {"usepdb": True},
        {"collectonly": True},
        {"trace": True},
        {"capture": "no"},
    ],
)
def test_t2644_a_choice_of_the_caller_is_left_alone(tmp_path: Path, over: dict[str, object]) -> None:
    option = _option(**over)
    assert not test_parallel.apply(option, ["tests/d"], _tree(tmp_path, test_parallel.MIN_FILES))
    assert option.numprocesses == over.get("numprocesses")


def test_t2644_xdist_off_stays_off(tmp_path: Path) -> None:
    option = Namespace(usepdb=False)  # `-p no:xdist`: the option does not exist
    assert not test_parallel.apply(option, ["tests/d"], _tree(tmp_path, test_parallel.MIN_FILES))


def test_t2644_a_small_or_focused_run_stays_in_process(tmp_path: Path) -> None:
    root = _tree(tmp_path, test_parallel.MIN_FILES)
    small = _tree(tmp_path / "s", 2)
    assert not test_parallel.wanted(_option(), ["tests/d/test_f1.py"], root)
    assert not test_parallel.wanted(_option(), ["tests/d/test_f1.py::test_x"], root)
    assert not test_parallel.wanted(_option(), ["-k", "x"], root)
    assert not test_parallel.wanted(_option(), ["tests"], small)


def test_t2644_the_switch_and_a_worker_turn_it_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _tree(tmp_path, test_parallel.MIN_FILES)
    monkeypatch.setenv(test_parallel.OFF_VAR, "1")
    assert not test_parallel.wanted(_option(), ["tests/d"], root)
    monkeypatch.delenv(test_parallel.OFF_VAR)
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
    assert not test_parallel.wanted(_option(), ["tests/d"], root)


def test_t2644_an_absolute_path_and_a_file_count(tmp_path: Path) -> None:
    root = _tree(tmp_path, 3)
    assert test_parallel.count_files(root, [str(root / "tests" / "d")]) == 3
    assert test_parallel.count_files(root, [str(root / "tests" / "d" / "test_f0.py")]) == 1
