"""Fast JSON reads for the hot paths (~1000 run files on every /api/board), stdlib json as the referee.

msgspec parses strict RFC 8259 JSON 3-4x faster than `json.loads` and gives the very same values (big ints,
key order, last duplicate wins). Whatever it rejects (NaN, Infinity, lone surrogates, a BOM, invalid UTF-8, a
torn file) goes through `json.loads` on the text exactly as `Path.read_text` gave it, so what was accepted,
and the error raised for what was not, stay as they were. Without msgspec installed everything is stdlib json.
Replies stay `json.dumps`: msgspec writes NaN as null and 1e+16 as 1e16, for ~0.7 ms a board.
"""

from __future__ import annotations

import json
from typing import Any

from . import quickread

try:
    import msgspec
except ImportError:  # pragma: no cover - a bare interpreter without the project's deps
    msgspec = None  # type: ignore[assignment]

_DECODE = msgspec.json.Decoder().decode if msgspec is not None else None
_REJECTED: tuple[type[Exception], ...] = (msgspec.MsgspecError,) if msgspec is not None else ()


def text_of(raw: bytes) -> str:
    """Decode bytes as `Path.read_text(encoding="utf-8")` does (universal newlines)."""
    text = raw.decode("utf-8")
    return text.replace("\r\n", "\n").replace("\r", "\n") if "\r" in text else text


def loads(raw: bytes | str) -> Any:  # noqa: ANN401 - any JSON value
    """Parse as `json.loads` does (bytes: as it does `path.read_text()`); raise what it raises."""
    if _DECODE is not None:
        try:
            return _DECODE(raw)
        except _REJECTED:
            pass
    return json.loads(text_of(raw) if isinstance(raw, bytes) else raw)


read_bytes = quickread.read_bytes  # a file's bytes, the GIL kept (quickread.py)
