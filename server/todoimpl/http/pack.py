"""Small answers: one tag per content, zstd or gzip on the wire (DOCS-page-load.md, "The board itself is light")."""

from __future__ import annotations

import gzip
import hashlib
import re
import threading
from collections import OrderedDict
from compression import zstd
from typing import TYPE_CHECKING, Final

from .reply import Reply

if TYPE_CHECKING:
    from collections.abc import Callable

MIN: Final = 1024  # a smaller body gains nothing
KEEP: Final = 12  # packed bodies held: each open page asks for the same few
_TYPES: Final = ("text/", "application/json", "application/javascript", "application/wasm")
# Differ in every build of the same answer. Inside a JSON string the quote is escaped, so only fields match.
_VOLATILE: Final = re.compile(rb'"(?:generated_at|scan_ms|scanned)":[-+.\deE]+')
_PACK: Final[dict[str, Callable[[bytes], bytes]]] = {
    "zstd": lambda body: zstd.compress(body, 3),
    "gzip": lambda body: gzip.compress(body, 4, mtime=0),
}
_lock = threading.Lock()
_packed: OrderedDict[tuple[str, str], bytes] = OrderedDict()


def content_tag(body: bytes) -> str:
    """Return the ETag of a JSON body: equal for two builds that differ only in when they were made."""
    return f'"{hashlib.blake2b(_VOLATILE.sub(b"", body), digest_size=12).hexdigest()}"'


def tag_of(reply: Reply) -> str | None:
    """Return the reply's ETag."""
    return next((value for name, value in reply.headers if name == "ETag"), None)


def tagged(reply: Reply) -> Reply:
    """Return a good answer with its content's ETag; a browser may keep it but asks each time."""
    if reply.status != 200:  # noqa: PLR2004 - an error is never kept
        return reply
    return Reply(
        reply.status,
        reply.body,
        reply.ctype,
        (("Cache-Control", "private, no-cache"), ("ETag", content_tag(reply.body))),
        reply.close,
    )


def coding(accept: str | None) -> str | None:
    """Return the best coding the client takes: zstd, gzip or None."""
    asked = {}
    for part in (accept or "").lower().split(","):
        name, _, quality = part.strip().partition(";")
        asked[name.strip()] = quality.replace(" ", "") not in {"q=0", "q=0.0", "q=0.00", "q=0.000"}
    return next((name for name in _PACK if asked.get(name)), None)


def packed(reply: Reply, accept: str | None) -> Reply:
    """Return the reply in the client's coding when that makes it smaller."""
    held = {name for name, _ in reply.headers}
    if len(reply.body) < MIN or not reply.ctype.startswith(_TYPES) or "Content-Encoding" in held:
        return reply
    vary = (*reply.headers, ("Vary", "Accept-Encoding"))
    if (how := coding(accept)) is None:
        return Reply(reply.status, reply.body, reply.ctype, vary, reply.close)
    key = (tag_of(reply) or "", how)
    with _lock:
        body = _packed.get(key) if key[0] else None
        if body is not None:
            _packed.move_to_end(key)
    if body is None:
        body = _PACK[how](reply.body)
        if key[0]:
            with _lock:
                _packed[key] = body
                while len(_packed) > KEEP:
                    _packed.popitem(last=False)
    return Reply(reply.status, body, reply.ctype, (*vary, ("Content-Encoding", how)), reply.close)
