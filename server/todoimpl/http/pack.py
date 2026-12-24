"""Small answers: one tag per content, zstd or gzip on the wire (DOCS-page-load.md, "The server sends less").

A page that asks with `Prefer: delta` also gets each answer as the dictionary of the next one (RFC 9842, Chromium
130 and newer): the next one then goes out as its difference to the one the browser holds, 0.6 KB instead of
489 KB for the sessions.
"""

from __future__ import annotations

import base64
import contextlib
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
# A Skippable frame that holds the dictionary's SHA-256 comes before the zstd frame (RFC 9842, section 5).
_DCZ_MAGIC: Final = b"\x5e\x2a\x4d\x18\x20\x00\x00\x00"
_DELTA: Final = {
    zstd.CompressionParameter.compression_level: 3,
    zstd.CompressionParameter.window_log: 23,  # the whole old body is in reach; a browser takes no more
    zstd.CompressionParameter.enable_long_distance_matching: 1,
}
# Old bodies kept to be a dictionary: three of the sessions, more of the others.
HELD_BYTES: Final = 8 * 1024 * 1024
_lock = threading.Lock()
_packed: OrderedDict[tuple[str, str], bytes] = OrderedDict()
_sent: OrderedDict[bytes, bytes] = OrderedDict()  # SHA-256 -> a body a browser may hold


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


def takes_coding(accept: str | None, name: str) -> bool:
    """Return whether an Accept-Encoding header names a coding without refusing it."""
    for part in (accept or "").lower().split(","):
        asked, _, quality = part.strip().partition(";")
        if asked.strip() == name:
            return quality.replace(" ", "") not in {"q=0", "q=0.0", "q=0.00", "q=0.000"}
    return False


def coding(accept: str | None) -> str | None:
    """Return the best coding the client takes: zstd, gzip or None."""
    return next((name for name in _PACK if takes_coding(accept, name)), None)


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


def _hold(body: bytes) -> None:
    """Keep a body that goes out as a dictionary; the oldest ones leave."""
    digest = hashlib.sha256(body).digest()
    with _lock:
        _sent[digest] = body
        _sent.move_to_end(digest)
        while len(_sent) > 1 and sum(map(len, _sent.values())) > HELD_BYTES:
            _sent.popitem(last=False)


def _dictionary(available: str | None) -> tuple[bytes, bytes] | None:
    """Return (SHA-256, body) of the answer the browser says it holds, when it is still here."""
    with contextlib.suppress(ValueError):
        digest = base64.b64decode((available or "").strip().strip(":"), validate=True)
        with _lock:
            old = _sent.get(digest)
        return None if old is None else (digest, old)
    return None


def differed(reply: Reply, path: str, accept: str | None, available: str | None) -> Reply:
    """Return a tagged answer as its difference to the one the browser holds, else `packed`; both name `path`."""
    if reply.status != 200 or len(reply.body) < MIN or coding(accept) != "zstd":  # noqa: PLR2004
        return packed(reply, accept)
    _hold(reply.body)
    kept = tuple(pair for pair in reply.headers if pair[0] != "Cache-Control")
    # A dictionary lives as long as its answer is fresh. The page sets If-None-Match itself, and such a fetch
    # never reads the browser's cache: the minute makes no page show an old answer.
    named = (*kept, ("Cache-Control", "private, max-age=60"), ("Use-As-Dictionary", f'match="{path}"'))
    old = _dictionary(available)
    if old is None or "dcz" not in {part.partition(";")[0].strip() for part in (accept or "").split(",")}:
        full = packed(Reply(reply.status, reply.body, reply.ctype, named, reply.close), accept)
        return _varied(full)
    delta = zstd.compress(reply.body, options=_DELTA, zstd_dict=zstd.ZstdDict(old[1], is_raw=True).as_prefix)
    body = _DCZ_MAGIC + old[0] + delta
    extra = (("Vary", "Accept-Encoding, Available-Dictionary"), ("Content-Encoding", "dcz"))
    return Reply(reply.status, body, reply.ctype, (*named, *extra), reply.close)


def _varied(reply: Reply) -> Reply:
    headers = tuple(
        (name, "Accept-Encoding, Available-Dictionary" if name == "Vary" else value)
        for name, value in reply.headers
    )
    return Reply(reply.status, reply.body, reply.ctype, headers, reply.close)
