"""Keep a no-limit step away from an X server that hangs.

2027-01-01: the graphics driver stuck Xorg in the kernel. It still took connections and never answered one, so every
test that opens mpv or Chromium, even without a window, waited for it until the step was cut, in repos that had
nothing to fix (card 76985112). A server that answers stays the step's display; nothing on the system changes.
"""

from __future__ import annotations

import os
import re
import socket
import struct
from pathlib import Path

SOCKETS = Path("/tmp/.X11-unix")  # noqa: S108 - where X servers listen
LOCAL = re.compile(r"^(?:unix)?:(\d+)(?:\.\d+)?$")
ANSWER = 3.0  # seconds; a healthy server needs a millisecond
HELLO = struct.pack("<cxHHHHxx", b"l", 11, 0, 0, 0)  # the first message of the X11 protocol, without a login


def hangs(display: str) -> bool:
    """Say whether the local X server of `display` is there but does not answer (a refusal is an answer)."""
    local = LOCAL.match(display)
    if not local:
        return False
    with socket.socket(socket.AF_UNIX) as server:
        server.settimeout(ANSWER)
        try:
            server.connect(str(SOCKETS / f"X{local[1]}"))
            server.sendall(HELLO)
            server.recv(1)
        except (TimeoutError, BlockingIOError):
            return True
        except OSError:
            return False  # no server: programs see that at once
    return False


def env() -> dict[str, str]:
    """Return empty display names when the desktop hangs, or nothing."""
    return {"DISPLAY": "", "WAYLAND_DISPLAY": ""} if hangs(os.environ.get("DISPLAY", "")) else {}
