"""The app sends any number of images (T2426): each goes up alone as `image_upload`, named by its id."""

import base64

from relayfakes import answer, board_handlers, req
from rtdb_relay.tests._fake_rtdb import FakeRtdb
from todoimpl.http.routes import Router
from todoimpl.newtask import noteimages, uploads

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


def test_t2426_an_image_upload_is_staged_and_answers_its_id(fake: FakeRtdb, router: Router) -> None:
    body = {"data_b64": base64.b64encode(PNG).decode()}
    [result] = answer(fake, board_handlers(router), [req("image_upload", body)])
    assert result["ok"] is True
    upload = result["data"]["upload"]
    assert upload["size"] == len(PNG)
    assert upload["name"] == "image.png"
    claimed = uploads.claim([upload["id"]], uploads.root())
    assert not isinstance(claimed, str)
    assert claimed[0].path.read_bytes() == PNG


def test_t2426_a_non_image_or_bad_base64_is_refused(fake: FakeRtdb, router: Router) -> None:
    bad = [req("image_upload", {"data_b64": base64.b64encode(b"hello world").decode()})]
    bad.append(req("image_upload", {"data_b64": "%%%%"}))
    big = PNG + b"0" * noteimages.MAX_INLINE
    bad.append(req("image_upload", {"data_b64": base64.b64encode(big).decode()}))
    results = answer(fake, board_handlers(router), bad)
    assert [(r["ok"], r["code"]) for r in results] == [(False, "bad_request")] * 3


def test_t2426_more_than_eight_images_are_fine() -> None:
    refs = noteimages.parse([{"upload": f"{i:032x}"} for i in range(40)])
    assert len(refs) == 40


def test_t2446_an_image_over_one_staging_chunk_is_staged_intact(fake: FakeRtdb, router: Router) -> None:
    # A 107 KB phone screenshot came back as its first 64 KiB followed by its start again: every staging read
    # returned the first n bytes. Each chunk now continues where the last one stopped.
    data = PNG + bytes(range(256)) * ((uploads.CHUNK * 2) // 256)
    body = {"data_b64": base64.b64encode(data).decode()}
    [result] = answer(fake, board_handlers(router), [req("image_upload", body)])
    claimed = uploads.claim([result["data"]["upload"]["id"]], uploads.root())
    assert not isinstance(claimed, str)
    assert claimed[0].path.read_bytes() == data


def test_19902e26_a_pdf_goes_up_with_its_name(fake: FakeRtdb, router: Router) -> None:
    # The app names every file that is no image; the envelope took `data_b64` alone, so no PDF could be sent.
    pdf = b"%PDF-1.7\n" + b"\0" * 64
    body = {"data_b64": base64.b64encode(pdf).decode(), "name": "spis-z-natury.pdf"}
    [result] = answer(fake, board_handlers(router), [req("image_upload", body)])
    assert result["ok"] is True, result
    upload = result["data"]["upload"]
    assert upload["name"] == "spis-z-natury.pdf"
    claimed = uploads.claim([upload["id"]], uploads.root())
    assert not isinstance(claimed, str)
    assert claimed[0].path.read_bytes() == pdf


def test_19902e26_a_name_that_is_no_short_text_is_refused(fake: FakeRtdb, router: Router) -> None:
    data = base64.b64encode(PNG).decode()
    bad = [req("image_upload", {"data_b64": data, "name": name}) for name in (5, "a" * 201)]
    results = answer(fake, board_handlers(router), bad)
    assert [(r["ok"], r["code"]) for r in results] == [(False, "bad_request")] * 2
