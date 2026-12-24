"""Sessions of kuhy's other devices: the laptop and the phone push their transcripts here (DOCS-sessions-devices.md).

Each device's hooks send the bytes its transcripts gained and which of its claudes live (`board_push.py` in
claude-config). They are kept as `<run root>/devices/<device>/projects/<dir>/<id>.jsonl`, the layout Claude Code
itself uses, so the scanner and the transcript page read them like this PC's own.

A push is gzipped: one JSON line `{device, live: {id: busy|idle}, files: [{path, at, size, mtime, reset?}]}`, then
the files' new bytes one after the other. `at` is where the bytes start; they are taken only when the mirror ends
there (or with `reset`, which starts the file over). The answer `{have: {path: length}}` says what the mirror
holds, so a device that lost its notes, or a mirror that lost a file, is right again after one more push.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import zlib
from pathlib import Path
from typing import Any

from todoimpl import atomic
from todoimpl.board.state import run_root

from . import live

NAME = re.compile(r"(?:laptop|phone|pc)(?:-[a-z0-9][a-z0-9-]{0,31})?")
FILE = re.compile(r"[A-Za-z0-9_-]{1,255}/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.jsonl")
MAX_RAW = 64 * 1024 * 1024  # of one push, unpacked; a device sends more in several
# What a device last said of its claudes counts this long: a closed lid or a dead battery sends no goodbye.
BUSY_SECONDS = 2 * 3600.0
LIVE_SECONDS = 86_400.0
STATES = frozenset({"busy", "idle"})
_LOCK = threading.Lock()


class PushError(ValueError):
    """The body of a push is not what a device sends."""


def root() -> Path:
    """Return the folder with one folder per device."""
    return run_root() / "devices"


def names() -> list[str]:
    """Return every device that ever pushed."""
    try:
        return sorted(name for name in os.listdir(root()) if NAME.fullmatch(name))
    except OSError:
        return []


def projects() -> tuple[Path, ...]:
    """Return each device's mirrored projects dir."""
    return tuple(root() / name / "projects" for name in names())


def of(path: str) -> str | None:
    """Return the device a transcript came from as the page names it ("laptop kuchynet"), None for this PC's own."""
    prefix = f"{root()}{os.sep}"
    return path[len(prefix) :].split(os.sep, 1)[0].replace("-", " ", 1) if path.startswith(prefix) else None


def reason(path: str) -> str | None:
    """Return why the board cannot open, move or delete the session of this transcript, None for one of this PC."""
    device = of(path)
    return None if device is None else f"it is on your {device}: go on there"


def _aliases(config: Path) -> frozenset[str]:
    """Return the host names an ssh config lists."""
    try:
        lines = config.read_text(encoding="utf-8").splitlines()
    except OSError:
        return frozenset()
    words = [line.split() for line in lines]
    return frozenset(name for w in words if w and w[0].lower() == "host" for name in w[1:])


_HOSTS: dict[tuple[str, int], frozenset[str]] = {}  # the last read of the ssh config, by its mtime


def ssh_host(path: str) -> str | None:
    """Return the ssh host the device of this transcript answers on, None for this PC, a phone or an unknown host."""
    name = (of(path) or "").replace(" ", "-", 1)
    kind, _, host = name.partition("-")
    if kind not in {"laptop", "pc"} or not host or not NAME.fullmatch(name):
        return None
    config = Path(os.environ.get("TODOIMPL_SSH_CONFIG") or Path.home() / ".ssh" / "config")
    try:
        stamp = (str(config), config.stat().st_mtime_ns)
    except OSError:
        return None
    if stamp not in _HOSTS:
        _HOSTS.clear()
        _HOSTS[stamp] = _aliases(config)
    return host if host in _HOSTS.get(stamp, ()) else None


def send_reason(path: str) -> str | None:
    """Return why no prompt can go into the session of this transcript, None when one can (`remote.py`)."""
    return None if ssh_host(path) is not None else reason(path)


def running() -> dict[str, str]:
    """Return {session id: busy|idle} of the live interactive claudes on every device, this PC's included."""
    here, away = live.running(), elsewhere()
    return away | here if away else here


def elsewhere(now: float | None = None) -> dict[str, str]:
    """Return {session id: busy|idle} of the claudes each other device last said it runs."""
    now = time.time() if now is None else now
    found: dict[str, str] = {}
    for name in names():
        try:
            said: Any = json.loads((root() / name / "live.json").read_bytes())
        except OSError, ValueError:
            continue
        age = now - float(said["at"])
        if age < LIVE_SECONDS:
            found |= said["live"] if age < BUSY_SECONDS else dict.fromkeys(said["live"], "idle")
    return found


def _unpack(body: bytes) -> tuple[dict[str, Any], memoryview]:
    """Return the push's JSON line and the bytes after it."""
    unzip = zlib.decompressobj(wbits=31)  # gzip
    try:
        raw = unzip.decompress(body, MAX_RAW)
        head, found, _ = raw.partition(b"\n")
        said = json.loads(head)
    except (zlib.error, ValueError) as exc:
        msg = "a push is gzip: a JSON line, then the files' bytes"
        raise PushError(msg) from exc
    if not unzip.eof or not found or not isinstance(said, dict):
        msg = f"a push is one JSON object line and at most {MAX_RAW} bytes"
        raise PushError(msg)
    return said, memoryview(raw)[len(head) + 1 :]


def _checked(said: dict[str, Any], length: int) -> tuple[str, dict[str, str], list[dict[str, Any]]]:
    """Return (device, live, files) of a push's JSON line, every field checked."""
    device, alive, files = said.get("device"), said.get("live"), said.get("files")
    if not isinstance(device, str) or not NAME.fullmatch(device):
        msg = "device must be laptop, phone or pc, with its host name"
        raise PushError(msg)
    if not isinstance(alive, dict) or not all(v in STATES for v in alive.values()):
        msg = "live must map session ids to busy or idle"
        raise PushError(msg)
    if not isinstance(files, list) or not all(isinstance(f, dict) for f in files):
        msg = "files must be a list of objects"
        raise PushError(msg)
    for f in files:
        if not isinstance(f.get("path"), str) or not FILE.fullmatch(f["path"]):
            msg = "a file's path is <project>/<session id>.jsonl"
            raise PushError(msg)
        if not all(isinstance(f.get(k), int) and f[k] >= 0 for k in ("at", "size", "mtime")):
            msg = "a file needs at, size and mtime"
            raise PushError(msg)
    if sum(f["size"] for f in files) != length:
        msg = "the bytes sent are not the sizes named"
        raise PushError(msg)
    return device, alive, files


def _take(folder: Path, item: dict[str, Any], data: memoryview) -> int:
    """Append one file's new bytes when they start where its mirror ends; return the mirror's length."""
    path = folder / item["path"]
    try:
        have = path.stat().st_size
    except OSError:
        have = 0
    reset = item.get("reset") is True and item["at"] == 0
    if not reset and item["at"] != have:
        return have
    if data or reset:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb" if reset else "ab") as handle:
            handle.write(data)
        os.utime(path, ns=(item["mtime"], item["mtime"]))  # the list orders and settles by when claude wrote
    return item["at"] + len(data)


def push(body: bytes, now: float | None = None) -> dict[str, Any]:
    """Take one device's push; return the lengths its mirror holds now, of the files it named."""
    said, data = _unpack(body)
    device, alive, files = _checked(said, len(data))
    have, start = {}, 0
    with _LOCK:
        folder = root() / device
        for item in files:
            have[item["path"]] = _take(folder / "projects", item, data[start : start + item["size"]])
            start += item["size"]
        stamp = {"at": time.time() if now is None else now, "live": alive}
        atomic.write_text(folder / "live.json", json.dumps(stamp), durable=False)
    return {"have": have}
