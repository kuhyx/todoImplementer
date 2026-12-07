"""Retired repos (kuhy, 2026-12-07): archived into kuhyx/archive*, or merged away and listed locally."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl.board import retired
from todoimpl.errors import archive
from todoimpl.umbrella import archived

if TYPE_CHECKING:
    from pathlib import Path

LIST = """# repos merged into another repo
hosts-blocker merged into kuhyx/digital-wellbeing/hosts-blocker
kuhyx/CV merged into kuhyx/personal-website/CV  # owner prefix and case are fine
bare-name

"""


@pytest.fixture
def listfile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "retired-repos"
    path.write_text(LIST, encoding="utf-8")
    monkeypatch.setenv("TODOIMPL_RETIRED", str(path))
    return path


@pytest.fixture
def folders(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    asked: list[str] = []
    held = {"archive": frozenset({"untools", "wut_computer_science"}), "archive-private": None}

    def ask(name: str) -> frozenset[str] | None:
        asked.append(name)
        return held[name]

    monkeypatch.setattr(retired, "ask", ask)
    return asked


def test_the_local_list_names_merged_repos(listfile: Path) -> None:
    assert retired.listed() == {
        "hosts-blocker": "merged into kuhyx/digital-wellbeing/hosts-blocker",
        "cv": "merged into kuhyx/personal-website/CV",
        "bare-name": "",
    }
    assert "digital-wellbeing/hosts-blocker" in str(retired.merged("kuhyx/hosts-blocker"))
    assert "listed in" in str(retired.merged("bare-name"))
    assert retired.merged("kuhyx/cv") is not None
    assert retired.merged("someone/hosts-blocker") is None
    assert retired.merged("kuhyx/digital-wellbeing") is None
    assert retired.merged(None) is None


def test_a_missing_list_retires_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TODOIMPL_RETIRED")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert retired.list_path() == tmp_path / ".config" / "todoImplementer" / "retired-repos"
    assert retired.listed() == {}


def test_an_archive_folder_is_retired_and_the_listing_is_cached(folders: list[str]) -> None:
    assert "kuhyx/archive" in str(retired.reason("kuhyx/WUT_Computer_Science", now=0.0))
    assert retired.reason("kuhyx/todo-app", now=1.0) is None
    assert retired.reason("Sepci0/untools", now=1.0) is None
    assert folders == ["archive", "archive-private"]  # a hit in the first archive asks no further
    retired.reason("kuhyx/todo-app", now=retired.RETRY)
    assert folders == ["archive", "archive-private"]  # a failed ask holds until RETRY has passed
    retired.reason("kuhyx/todo-app", now=retired.RETRY + 2.0)
    assert folders == ["archive", "archive-private", "archive-private"]
    retired.forget()
    retired.reason("kuhyx/todo-app", now=retired.RETRY + 3.0)
    assert folders.count("archive") == 2


def test_a_hit_on_an_old_listing_asks_again(monkeypatch: pytest.MonkeyPatch) -> None:
    held = {"archive": frozenset({"testsandmisc", "rally"}), "archive-private": frozenset()}
    asked: list[str] = []

    def ask(name: str) -> frozenset[str] | None:
        asked.append(name)
        return held[name]

    monkeypatch.setattr(retired, "ask", ask)
    assert retired.reason("kuhyx/testsAndMisc", now=0.0) is not None
    assert retired.reason("kuhyx/testsAndMisc", now=retired.RECHECK) is not None
    assert asked == ["archive"]  # a hit on a fresh listing asks nothing more
    held["archive"] = frozenset({"rally"})  # kuhy took testsAndMisc back out of the archive
    assert retired.reason("kuhyx/testsAndMisc", now=retired.RECHECK + 1.0) is None
    assert asked == ["archive", "archive", "archive-private"]
    assert retired.reason("kuhyx/todo-app", now=retired.RECHECK + 2.0) is None
    assert asked == ["archive", "archive", "archive-private"]  # a miss keeps the listing for TTL


def test_retired_repos_read_as_archived(listfile: Path, folders: list[str]) -> None:
    assert archived.archived("kuhyx/hosts-blocker")
    assert archived.archived("kuhyx/untools")
    assert archive.archived("kuhyx/daily-limits") is False  # not on this test's list
    assert archive.archived("kuhyx/hosts-blocker")
    assert archive.archived("kuhyx/untools")


def test_ask_reads_gh_and_fails_soft(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    gh = tmp_path / "gh"
    script = '#!/bin/sh\n[ "$2" = repos/kuhyx/archive/contents/ ] || exit 1\nprintf "Rally\\n\\nUntools\\n"\n'
    gh.write_text(script)
    gh.chmod(0o755)
    monkeypatch.setattr(retired, "GH", str(gh))
    assert retired.ask("archive") == frozenset({"rally", "untools"})
    assert retired.ask("archive-private") is None
    monkeypatch.setattr(retired, "GH", str(tmp_path / "missing"))
    assert retired.ask("archive") is None
