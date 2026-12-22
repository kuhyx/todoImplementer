"""Send to Claude with any file, not only images.

kuhy, 2026-12-22: "attach anything not only images ... files, pdfs, documents, binaries whatever". A staged
upload that is no image goes to the inbox as `[File #N]`, its extension from its name.
"""

import asyncio
import base64
from pathlib import Path

import pytest
from servicefakes import Rig
from todoimpl.board.state import run_dir
from todoimpl.http.backend import BackendError
from todoimpl.newtask import noteimages, uploads
from todoimpl.relay import imageupload

PNG = b"\x89PNG\r\n\x1a\n" + b"png-bytes"
PDF = b"%PDF-1.7 a report"


@pytest.fixture
def staging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    base = tmp_path / "uploads"
    monkeypatch.setenv("TODOIMPL_UPLOADS_ROOT", str(base))
    return base


def stage(base: Path, data: bytes, name: str) -> str:
    left = [data, b""]
    return uploads.stage(lambda _n: left.pop(0), len(data), name, base).id


def test_a_pdf_and_a_binary_go_to_the_inbox_beside_an_image(rig: Rig, staging: Path) -> None:
    rig.run("t1", "implement", session_id="s")
    ids = (
        stage(staging, PNG, "a.png"),
        stage(staging, PDF, "Report.PDF"),
        stage(staging, b"\x7fELF", "tool"),
    )
    rig.backend.send("t1", "see [Image #1], [File #2] and [File #3]", ids)
    ((_kind, _card, text),) = [call[:3] for call in rig.scheduler.calls]
    inbox = sorted((run_dir(rig.root, "t1") / "inbox").iterdir())
    assert [p.suffix for p in inbox] == [".png", ".pdf", ".bin"]
    assert [p.read_bytes() for p in inbox] == [PNG, PDF, b"\x7fELF"]
    assert "(runner) kuhy attached files:" in text
    assert "[Image #1] = /" in text
    assert "[File #2] = /" in text
    assert "[File #3] = /" in text


def test_a_file_over_the_file_cap_is_refused(
    rig: Rig, staging: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(uploads, "MAX_FILE", 4)
    rig.run("t1", "implement", session_id="s")
    with pytest.raises(BackendError) as caught:
        rig.backend.send("t1", "x", (stage(staging, PDF, "r.pdf"),))
    assert "file 1 is over" in caught.value.message


def test_an_inline_non_image_is_still_refused() -> None:
    raw = {"data_b64": base64.b64encode(PDF).decode()}
    with pytest.raises(noteimages.ImageError):
        noteimages.parse([raw])


def test_only_images_keep_the_images_legend(tmp_path: Path) -> None:
    (tmp_path / "1.png").write_bytes(PNG)
    (tmp_path / "1.pdf").write_bytes(PDF)
    assert noteimages.legend((tmp_path / "1.png",)).startswith(noteimages.LEGEND)
    assert (
        noteimages.legend((tmp_path / "1.pdf",))
        == f"{noteimages.FILES_LEGEND}\n[File #1] = {tmp_path / '1.pdf'}"
    )


def test_the_phone_stages_any_named_file(staging: Path) -> None:
    body = {"data_b64": base64.b64encode(PDF).decode(), "name": "notes/Report.pdf"}
    upload = asyncio.run(imageupload.handle(body))["data"]["upload"]
    assert (upload["name"], upload["size"]) == ("Report.pdf", len(PDF))
    assert (staging / upload["id"] / "data").read_bytes() == PDF


def test_an_inline_file_with_its_name_is_a_file(tmp_path: Path) -> None:
    raw = [
        {"data_b64": base64.b64encode(PNG).decode()},
        {"data_b64": base64.b64encode(PDF).decode(), "name": "a.pdf"},
    ]
    refs = noteimages.parse(raw)
    assert refs == (PNG, noteimages.Named(PDF, "a.pdf"))
    paths = noteimages.write(noteimages.resolve(refs, tmp_path), tmp_path / "inbox", "")
    assert [p.name for p in paths] == ["1.png", "2.pdf"]
    assert noteimages.legend(paths).splitlines()[1:] == [
        f"[Image #1] = {paths[0]}",
        f"[File #2] = {paths[1]}",
    ]


@pytest.mark.parametrize(
    "item", [{"data_b64": "JVBERi0x", "name": 3}, {"data_b64": "JVBERi0x", "x": "a"}, {}]
)
def test_a_malformed_inline_item_is_refused(item: dict[str, object]) -> None:
    with pytest.raises(noteimages.ImageError, match="must be"):
        noteimages.parse([item])
