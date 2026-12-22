"""Chromium CDP plumbing for page_check.py: launch, websocket client, screenshots."""

import base64
import json
import os
import struct
import subprocess
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import websocket

CHROMIUM = "/usr/bin/chromium"
PORT = int(os.environ.get("CDP_PORT", "9347"))


def png_size(data: bytes) -> tuple[int, int]:
    """Return (width, height) from a PNG's IHDR chunk."""
    width, height = struct.unpack(">II", data[16:24])
    return int(width), int(height)


def capture_exact(call: Callable[..., dict[str, Any]], size: tuple[int, int], tries: int = 20) -> bytes:
    """Screenshot the viewport at exactly `size`.

    Right after a fresh headless launch the first capture can come back at the default 640x360 surface even
    though the metrics override is set, so clip explicitly and retry until the PNG has the requested size.
    """
    clip = {"x": 0, "y": 0, "width": size[0], "height": size[1], "scale": 1}
    for _ in range(tries):
        data = base64.b64decode(
            call("Page.captureScreenshot", format="png", captureBeyondViewport=True, clip=clip)["data"]
        )
        if png_size(data) == size:
            return data
        time.sleep(0.25)
    raise SystemExit(f"screenshot is {png_size(data)}, wanted {size}")


class Cdp:
    """Minimal CDP client over one page websocket; collects console errors and exceptions."""

    def __init__(self, ws_url: str) -> None:
        self.ws = websocket.create_connection(ws_url, suppress_origin=True, timeout=20)
        self.next_id = 0
        self.errors: list[str] = []
        self.size: tuple[int, int] | None = None

    def set_viewport(self, width: int, height: int, mobile: bool) -> None:
        """Emulate the viewport and remember it so shots come out at exactly this size."""
        self.call(
            "Emulation.setDeviceMetricsOverride",
            width=width,
            height=height,
            deviceScaleFactor=1,
            mobile=mobile,
        )
        self.size = (width, height)

    def call(self, method: str, **params: Any) -> dict[str, Any]:
        self.next_id += 1
        self.ws.send(json.dumps({"id": self.next_id, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("method") == "Runtime.exceptionThrown":
                self.errors.append(msg["params"]["exceptionDetails"]["text"])
            if msg.get("method") == "Runtime.consoleAPICalled" and msg["params"]["type"] == "error":
                self.errors.append(
                    " ".join(str(a.get("value", a.get("description", ""))) for a in msg["params"]["args"])
                )
            if msg.get("method") == "Log.entryAdded" and msg["params"]["entry"]["level"] == "error":
                self.errors.append(msg["params"]["entry"]["text"])
            if msg.get("id") == self.next_id:
                return msg.get("result", {})

    def js(self, expr: str) -> Any:
        result = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return result.get("result", {}).get("value")

    def shot(self, path: Path) -> None:
        if self.size is None:
            path.write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))
        else:
            path.write_bytes(capture_exact(self.call, self.size))


def launch(width: int, height: int, profile: str) -> subprocess.Popen[bytes]:
    args = [
        CHROMIUM,
        "--headless=new",
        f"--remote-debugging-port={PORT}",
        f"--user-data-dir={profile}",
        "--disable-extensions",
        "--no-first-run",
        "--disable-gpu",
        f"--window-size={width},{height}",
        "about:blank",
    ]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=1).read()
            return proc
        except OSError:
            time.sleep(0.2)
    proc.kill()
    raise SystemExit("chromium did not start")


def page_ws() -> str:
    targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=5).read())
    return str(next(t for t in targets if t["type"] == "page")["webSocketDebuggerUrl"])


def goto(cdp: Cdp, url: str, wait: float = 1.6) -> None:
    cdp.call("Page.navigate", url=url)
    time.sleep(wait)
