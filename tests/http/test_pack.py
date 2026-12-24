"""Small answers: a 304 for unchanged content, zstd or gzip on the wire, one build's bytes kept."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
from compression import zstd

from todoimpl.http import pack
from todoimpl.http.kept import Kept
from todoimpl.http.reply import Reply, json_reply, unchanged


def _board(at: float, title: str = "a") -> Reply:
    return json_reply({"generated_at": at, "tasks": [title] * 1000})


def test_two_builds_of_the_same_content_share_one_tag_and_reply() -> None:
    builds = iter([_board(1.5), _board(2.5), _board(3.5, "b")])
    kept = Kept(lambda: next(builds))
    first, second, third = kept.get(), kept.get(), kept.get()
    assert second is first
    assert unchanged(second, pack.tag_of(first)).status == 304
    assert pack.tag_of(third) != pack.tag_of(first)


def test_a_field_name_inside_a_text_is_content() -> None:
    one, two = (json_reply({"text": f'"generated_at":{n}'}).body for n in (1, 2))
    assert pack.content_tag(one) != pack.content_tag(two)


def test_the_client_gets_the_coding_it_takes() -> None:
    reply = pack.tagged(_board(1.0))
    small = pack.packed(reply, "gzip, deflate, br, zstd")
    assert ("Content-Encoding", "zstd") in small.headers
    assert zstd.decompress(small.body) == reply.body
    assert json.loads(gzip.decompress(pack.packed(reply, "gzip").body)) == json.loads(reply.body)
    assert pack.packed(reply, None).body == reply.body
    assert pack.coding("zstd;q=0, gzip;q=0.5") == "gzip"


def test_errors_images_and_tiny_answers_go_out_as_they_are() -> None:
    assert pack.tag_of(pack.tagged(json_reply({"ok": False}, 500))) is None
    shot = Reply(200, b"x" * 5000, "image/png")
    assert pack.packed(shot, "zstd") is shot
    assert pack.packed(json_reply({}), "zstd").body == b"{}"


def _undo(reply: Reply, old: bytes) -> bytes:
    """Decode a dcz body the way a browser does: magic, the dictionary's SHA-256, one zstd frame."""
    assert reply.body[:8] == bytes.fromhex("5e2a4d1820000000")
    assert reply.body[8:40] == hashlib.sha256(old).digest()
    return zstd.decompress(reply.body[40:], zstd_dict=zstd.ZstdDict(old, is_raw=True).as_prefix)


def test_a_browser_that_holds_the_last_answer_gets_only_the_difference() -> None:
    rows = [{"id": hashlib.sha256(str(n).encode()).hexdigest()} for n in range(2000)]
    one = pack.tagged(json_reply({"sessions": rows}))
    two = pack.tagged(json_reply({"sessions": [{"id": "new"}, *rows]}))
    accept = "gzip, br, zstd, dcb, dcz"
    first = pack.differed(one, "/api/sessions", accept, None)
    assert dict(first.headers)["Use-As-Dictionary"] == 'match="/api/sessions"'
    assert zstd.decompress(first.body) == one.body
    held = f":{base64.b64encode(hashlib.sha256(one.body).digest()).decode()}:"
    second = pack.differed(two, "/api/sessions", accept, held)
    assert dict(second.headers)["Content-Encoding"] == "dcz"
    assert "Available-Dictionary" in dict(second.headers)["Vary"]
    assert _undo(second, one.body) == two.body
    assert len(second.body) < 300 < len(first.body)
    for unknown in (":AAAA:", "junk", None):  # another server's answer: the whole body
        assert zstd.decompress(pack.differed(two, "/api/sessions", accept, unknown).body) == two.body


def test_old_bodies_leave_when_they_are_too_many() -> None:
    for n in range(12):
        pack.differed(pack.tagged(Reply(200, bytes([n]) * 1_000_000)), "/x", "zstd", None)
    assert sum(map(len, pack._sent.values())) <= pack.HELD_BYTES
