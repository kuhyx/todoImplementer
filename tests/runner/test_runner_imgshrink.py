"""A board turn's screenshots leave the machine with a long side of at most 1,280 pixels (2026-12-11)."""

import base64
import io
import json

from PIL import Image
from todoimpl.runner import imgshrink, trimproxy


def _b64(size: tuple[int, int], fmt: str = "PNG") -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(buf, fmt)
    return base64.b64encode(buf.getvalue()).decode()


def _size(data: str) -> tuple[int, int]:
    with Image.open(io.BytesIO(base64.b64decode(data))) as img:
        return img.size


def _image(data: str, media: str = "image/png") -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": media, "data": data}}


def test_a_phone_screenshot_in_a_tool_result_is_scaled_to_1280_and_the_same_bytes_each_request() -> None:
    req = {
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "t1", "content": [_image(_b64((1080, 2400)))]}
                ],
            }
        ]
    }
    first = trimproxy.trim(req)
    imgshrink._MEMO.clear()  # a fresh decode gives the same bytes: the prompt cache still matches
    second = trimproxy.trim(req)
    data = first["messages"][0]["content"][0]["content"][0]["source"]["data"]
    assert _size(data) == (576, 1280)
    assert json.dumps(first) == json.dumps(second)
    assert _size(req["messages"][0]["content"][0]["content"][0]["source"]["data"]) == (
        1080,
        2400,
    )  # input kept


def test_a_jpeg_attachment_is_scaled_and_stays_jpeg() -> None:
    block = _image(_b64((2732, 1536), "JPEG"), "image/jpeg")
    imgshrink.shrink_block(block)
    raw = base64.b64decode(block["source"]["data"])
    assert raw[:2] == b"\xff\xd8"
    assert _size(block["source"]["data"]) == (1280, 720)


def test_small_odd_and_broken_images_go_through_unchanged() -> None:
    small = _b64((480, 1000))
    gif = _b64((3000, 3000), "GIF")
    for data, media in (
        (small, "image/png"),
        (gif, "image/gif"),
        ("not base64!", "image/png"),
        (_b64((10, 10))[:40], "image/png"),
    ):
        block = _image(data, media)
        imgshrink.shrink_block(block)
        assert block["source"]["data"] == data
    url = {"type": "image", "source": {"type": "url", "url": "https://x/y.png"}}
    imgshrink.shrink_block(url)
    assert url["source"] == {"type": "url", "url": "https://x/y.png"}


def test_the_memo_is_bounded() -> None:
    imgshrink._MEMO.clear()
    for i in range(imgshrink.MEMO_MAX + 5):
        imgshrink.shrink_data(_b64((20 + i, 20)), "image/png")
    assert len(imgshrink._MEMO) == imgshrink.MEMO_MAX
