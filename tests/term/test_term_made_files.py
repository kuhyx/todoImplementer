"""The file a session made: found in its transcript, opened by the server's own saved path only (7fedabfb-2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from todoimpl.http import bodies
from todoimpl.relay import kinds
from todoimpl.term import madefiles, opener


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / "Downloads").mkdir()
    return tmp_path


def _write(home: Path, *blocks: dict[str, Any]) -> str:
    path = home / "t.jsonl"
    rows = [{"type": "assistant", "message": {"content": [b]}} for b in blocks]
    path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows))
    return str(path)


def _text(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def _sent(*files: str) -> dict[str, Any]:
    return {"type": "tool_use", "name": "SendUserFile", "input": {"files": list(files)}}


def test_a_named_file_is_found_and_the_newest_wins(home: Path) -> None:
    ships, old = home / "Downloads/navy-ships-3d.html", home / "old.png"
    ships.touch()
    old.touch()
    assert madefiles.newest(_write(home, _sent(str(old)), _text("Open ~/Downloads/navy-ships-3d.html in your browser."))) == str(ships)
    assert madefiles.newest(_write(home, _text("Look at `~/Downloads/navy-ships-3d.html`"), _sent(str(old)))) == str(old)


def test_what_xdg_open_could_run_never_counts(home: Path) -> None:
    for name in ("a.sh", "a.desktop", "a.py"):
        (home / name).touch()
        assert madefiles.newest(_write(home, _sent(str(home / name)), _text(f"See ~/{name}"))) is None
    (home / "b.html").symlink_to(home / "a.sh")  # the real file's name decides
    assert madefiles.newest(_write(home, _sent(str(home / "b.html")))) is None


def test_gone_source_and_hidden_files_do_not_count(home: Path) -> None:
    wt = home / "wt"
    wt.mkdir()
    (wt / "index.html").touch()
    (home / ".cache").mkdir()
    (home / ".cache/x.png").touch()
    said = _write(home, _text("~/gone.pdf, ~/wt/index.html, https://a.b/c.html and ~/.cache/x.png"))
    assert madefiles.newest(said, wt) is None
    assert madefiles.newest(_write(home, _sent(str(home / ".cache/x.png")))) == str(home / ".cache/x.png")


def test_show_opens_the_file_or_its_folder_with_no_shell(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[list[str]] = []
    monkeypatch.setattr(opener, "display", lambda: ":0")
    monkeypatch.setattr(opener.shutil, "which", lambda _name: "/usr/bin/xdg-open")
    monkeypatch.setattr(opener, "_run", ran.append)
    path = home / "a b; rm.html"
    with pytest.raises(RuntimeError, match=madefiles.GONE):
        madefiles.show(str(path))
    path.touch()
    madefiles.show(str(path))
    madefiles.show(str(path), folder=True)
    assert [cmd[-2:] for cmd in ran] == [["xdg-open", str(path)], ["xdg-open", str(home)]]


def test_the_phone_relay_never_offers_them() -> None:
    assert {"open-file", "open-folder"} <= bodies.PC_ONLY
    assert not {"task_open_file", "task_open_folder"} & set(kinds.ROUTED)
    assert bodies.check("open-file", {"path": "/etc/passwd"}) == "body must be empty"
