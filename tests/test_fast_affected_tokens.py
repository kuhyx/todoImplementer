"""`make fast` selection: what a name in a test or a doc points at (scripts/fast_affected.py `Graph._token`, T2656).

A bare word equal to a directory's name used to expand to every file of that directory, so one changed
`stall_report.py` made 61 unrelated files "hot" and the cold gate ran 287 test files for a 5-file change.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import fast_affected as fa  # noqa: E402

PATHS = {
    "scripts/stall_report.py",
    "server/todoimpl/stall/tally.py",
    "server/todoimpl/stall/__init__.py",
    "server/todoimpl/runner/checks.py",
    "tests/stall/test_stall_tally.py",
}


@pytest.fixture
def graph() -> fa.Graph:
    return fa.Graph(set(PATHS))


@pytest.mark.parametrize("word", ["stall", "scripts", "runner", "todoimpl"])
def test_t2656_a_bare_directory_name_names_no_file(graph: fa.Graph, word: str) -> None:
    assert graph.token(word) == frozenset()


def test_t2656_a_directory_named_by_its_path_names_its_files(graph: fa.Graph) -> None:
    assert graph.token("server/todoimpl/stall") == frozenset(
        {"server/todoimpl/stall/tally.py", "server/todoimpl/stall/__init__.py"}
    )


def test_t2656_a_directory_named_by_a_path_suffix_names_its_files(graph: fa.Graph) -> None:
    assert graph.token("todoimpl/stall") == frozenset(
        {"server/todoimpl/stall/tally.py", "server/todoimpl/stall/__init__.py"}
    )


def test_t2656_a_trailing_slash_names_the_directory(graph: fa.Graph) -> None:
    assert graph.token("scripts/") == frozenset({"scripts/stall_report.py"})


def test_t2656_a_file_basename_names_that_file_only(graph: fa.Graph) -> None:
    assert graph.token("stall_report.py") == frozenset({"scripts/stall_report.py"})
    assert graph.token("tally.py") == frozenset({"server/todoimpl/stall/tally.py"})


def test_t2656_a_path_names_that_file(graph: fa.Graph) -> None:
    assert graph.token("runner/checks.py") == frozenset({"server/todoimpl/runner/checks.py"})


def test_t2656_a_string_with_a_bare_directory_word_names_no_file(graph: fa.Graph) -> None:
    assert graph.string("see the stall work") == frozenset()
