"""POST /api/devices/push: another device of kuhy's sends what its transcripts gained (`sessions/devices.py`).

It comes from a hook, not a browser, so it carries neither the device cookie nor the CSRF token: a key of its own
in `X-Todoimpl-Push-Key`, good for this route alone, and it works at night too (a session does not stop at 22:55).
The key is `~/.config/todoImplementer/push.key`, the same file on every device (DOCS-sessions-devices.md).
"""

from __future__ import annotations

import hmac
import os
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.sessions import devices

from .reply import Reply, error_reply, json_reply

if TYPE_CHECKING:
    from collections.abc import Callable

    from .upload import Headers

PATH = "/api/devices/push"
KEY_HEADER = "X-Todoimpl-Push-Key"
MAX_BODY = 32 * 1024 * 1024


def key_path() -> Path:
    """`$TODOIMPL_PUSH_KEY`, else ~/.config/todoImplementer/push.key."""
    given = os.environ.get("TODOIMPL_PUSH_KEY")
    return Path(given) if given else Path.home() / ".config" / "todoImplementer" / "push.key"


def _known(given: str | None) -> bool:
    try:
        key = key_path().read_bytes().strip()
    except OSError:
        return False
    return bool(key) and given is not None and hmac.compare_digest(key, given.encode())


def handle(headers: Headers, read: Callable[[int], bytes]) -> Reply:
    """Take the push and answer what the mirror holds; a refusal closes the connection with the body unread."""
    if headers.get("Origin") is not None or not _known(headers.get(KEY_HEADER)):
        return error_reply("forbidden", "wrong push key", close=True)
    size = headers.get("Content-Length") or ""
    if not size.isdecimal() or int(size) > MAX_BODY:
        return error_reply("bad_request", f"a push has a Content-Length of at most {MAX_BODY}", close=True)
    try:
        return json_reply(devices.push(read(int(size))))
    except devices.PushError as exc:
        return error_reply("bad_request", str(exc))
    except OSError:  # a full disk, or the socket timed out
        return error_reply("internal", "the push could not be stored", close=True)
