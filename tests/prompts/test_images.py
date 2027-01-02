"""Todo images: the session reads dufs links as local files (it cannot log in to the dufs URL)."""

from __future__ import annotations

from pathlib import Path

import pytest
from todoimpl.newtask import images

URL = "https://kuhy-cloud.duckdns.org/todo-images"


def test_root_is_the_env_or_the_dufs_folder_under_home() -> None:
    assert images.root({"TODOIMPL_IMAGES_ROOT": "/x/imgs", "HOME": "/h"}) == Path("/x/imgs")
    assert images.root({"HOME": "/h"}) == Path("/h/data/cloud/todo-images")


def test_localize_rewrites_every_dufs_link_and_lists_the_files() -> None:
    text = f"see ![]({URL}/abc-1/one.jpg) and ![x]({URL}/abc-1/two.png)\nkeep https://example.com/a.jpg"
    out, found = images.localize(text, Path("/imgs"))
    assert out == "see ![](/imgs/abc-1/one.jpg) and ![x](/imgs/abc-1/two.png)\nkeep https://example.com/a.jpg"
    assert found == (Path("/imgs/abc-1/one.jpg"), Path("/imgs/abc-1/two.png"))


def test_localize_leaves_unsafe_names_alone() -> None:
    text = f"{URL}/../etc/passwd {URL}/a/b.TOOLONGEXTENSIONX"
    assert images.localize(text, Path("/imgs")) == (text, ())


def test_session_dirs_name_the_root_only_when_it_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TODOIMPL_IMAGES_ROOT", str(tmp_path / "imgs"))
    assert images.session_dirs() == ()
    (tmp_path / "imgs").mkdir()
    assert images.session_dirs() == (tmp_path / "imgs",)


def test_copy_into_keeps_the_source_path_when_the_run_dir_cannot_be_written(tmp_path: Path) -> None:
    src = tmp_path / "f" / "a.pdf"
    src.parent.mkdir()
    src.write_bytes(b"x")
    blocker = tmp_path / "run"
    blocker.write_text("a file, not a dir")
    assert images.copy_into((src,), blocker) == (src,)
