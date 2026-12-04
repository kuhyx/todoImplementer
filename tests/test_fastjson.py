"""fastjson and quickread: the same values and errors as `json.loads(path.read_text())`, only faster."""

import ctypes
import json
import threading
from pathlib import Path
from typing import Any

import pytest
from todoimpl import fastjson, quickread

ACCEPTED = [
    b'{"a": 1, "a": 2, "b": [true, false, null]}',
    b"123456789012345678901234567890",
    b" -0.0 \n",
    b'"caf\xc3\xa9 \\u2028 \\ud83d\\ude00"',
    b"NaN",  # stdlib only: msgspec rejects it, the fallback reads it
    b"[Infinity, -Infinity, 1e400]",
    b'"\\ud800"',  # a lone surrogate
    b'{"crlf": 1,\r\n "cr": 2}\r',
]
REJECTED = [b"", b"{", b'{"a":1,}', b"\xef\xbb\xbf{}", b"\xff", b'"a\x01"', b"[1] 2"]


def same(a: Any, b: Any) -> bool:
    return json.dumps(a, sort_keys=False) == json.dumps(b, sort_keys=False) and type(a) is type(b)


@pytest.mark.parametrize("raw", ACCEPTED)
def test_loads_reads_what_read_text_and_json_loads_read(tmp_path: Path, raw: bytes) -> None:
    path = tmp_path / "f.json"
    path.write_bytes(raw)
    assert same(fastjson.loads(raw), json.loads(path.read_text(encoding="utf-8")))
    assert same(fastjson.loads(raw.decode("utf-8")), json.loads(raw.decode("utf-8")))


@pytest.mark.parametrize("raw", REJECTED)
def test_loads_rejects_what_they_reject_with_their_error(tmp_path: Path, raw: bytes) -> None:
    path = tmp_path / "f.json"
    path.write_bytes(raw)
    try:
        json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        expected: type[Exception] = type(exc)
    with pytest.raises(expected):
        fastjson.loads(raw)


@pytest.mark.parametrize(
    "size", [0, 1, quickread.CHUNK - 1, quickread.CHUNK, quickread.CHUNK + 1, 5 * quickread.CHUNK]
)
def test_read_bytes_reads_every_size_whole(tmp_path: Path, size: int) -> None:
    path = tmp_path / "f"
    data = bytes(i % 251 for i in range(size))
    path.write_bytes(data)
    assert quickread.read_bytes(path) == data
    assert quickread.read_bytes(str(path)) == data
    assert quickread._read_os(path) == data


def test_read_bytes_raises_as_open_does(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError) as missing:
        quickread.read_bytes(tmp_path / "nope.json")
    assert missing.value.filename == str(tmp_path / "nope.json")
    with pytest.raises(IsADirectoryError):
        quickread.read_bytes(tmp_path)
    (tmp_path / "file").write_text("x")
    with pytest.raises(NotADirectoryError):
        quickread.read_bytes(tmp_path / "file" / "state.json")


def test_read_bytes_sees_every_write_at_once(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    for n in range(20):
        path.write_text(json.dumps({"n": n}))
        assert fastjson.loads(quickread.read_bytes(path)) == {"n": n}  # no cache, ever


def test_threads_each_read_their_own_file(tmp_path: Path) -> None:
    files = []
    for i in range(8):
        files.append(tmp_path / f"{i}.bin")
        files[-1].write_bytes(bytes([i]) * (quickread.CHUNK + i * 1000))
    bad: list[int] = []

    def reader(i: int) -> None:
        want = bytes([i]) * (quickread.CHUNK + i * 1000)
        bad.extend(i for _ in range(200) if quickread.read_bytes(files[i]) != want)

    threads = [threading.Thread(target=reader, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert bad == []


def test_on_linux_reads_go_through_libc_with_the_gil_kept() -> None:
    """PyDLL calls keep the GIL: no 5 ms convoy wait per file while another thread runs (quickread.py)."""
    assert quickread._LIBC is not None
    for func in quickread._LIBC:
        assert func._flags_ & ctypes._FUNCFLAG_PYTHONAPI  # type: ignore[attr-defined]
