"""Shrink the screenshots a board turn sends, on their way out through the trim proxy (2026-12-11).

A Read of a 1080x2400 phone screenshot reaches the API at 900x2000 (Claude Code's own cap), about 2,400
tokens, and every later request of the turn carries it again. From 2026-12-05 to 12-12 board turns read
4,080 images (10M tokens, 16% of the board's spend), 2,977 of them phone screenshots. Here the long side is
capped at `LONG_SIDE` pixels: the same phone shot becomes 576x1280, about 980 tokens, and its text (37 px on
the phone) stays 20 px tall. The result depends only on the image bytes, so every request of a turn sends
the same bytes again and the prompt cache still matches; `_MEMO` keeps a turn from decoding an image twice.
An image the shrink does not understand, or one already small enough, goes through unchanged.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
from typing import Any

from PIL import Image, UnidentifiedImageError

LONG_SIDE = 1280
FORMATS = {"image/png": "PNG", "image/jpeg": "JPEG"}
MEMO_MAX = 256
_MEMO: dict[str, str] = {}

type Block = dict[str, Any]


def _encode(img: Image.Image, fmt: str) -> bytes:
    buf = io.BytesIO()
    if fmt == "JPEG":
        img.convert("RGB").save(buf, "JPEG", quality=85)
    else:
        img.save(buf, "PNG", optimize=False)
    return buf.getvalue()


def shrink_data(data: str, media_type: str) -> str:
    """Return base64 `data` with its long side capped at `LONG_SIDE`; the input when small or unreadable."""
    fmt = FORMATS.get(media_type)
    if fmt is None:
        return data
    key = hashlib.sha256(f"{media_type}:{data}".encode()).hexdigest()
    if key in _MEMO:
        return _MEMO[key]
    out = data
    try:
        with Image.open(io.BytesIO(base64.b64decode(data, validate=True))) as img:
            long_side = max(img.size)
            if long_side > LONG_SIDE:
                scale = LONG_SIDE / long_side
                size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
                out = base64.b64encode(_encode(img.resize(size, Image.Resampling.LANCZOS), fmt)).decode()
    except binascii.Error, ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError:
        out = data
    if len(_MEMO) >= MEMO_MAX:
        _MEMO.pop(next(iter(_MEMO)))
    _MEMO[key] = out
    return out


def shrink_block(block: Block) -> None:
    """Shrink an image block in place, and the images inside a tool result."""
    if block.get("type") == "image":
        src = block.get("source")
        if isinstance(src, dict) and src.get("type") == "base64" and isinstance(src.get("data"), str):
            src["data"] = shrink_data(src["data"], str(src.get("media_type", "")))
    elif block.get("type") == "tool_result" and isinstance(block.get("content"), list):
        for inner in block["content"]:
            if isinstance(inner, dict):
                shrink_block(inner)
