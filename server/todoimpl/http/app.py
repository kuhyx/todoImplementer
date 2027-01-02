"""ThreadingHTTPServer wiring: one Handler class that only moves bytes between sockets and the Router."""

from __future__ import annotations

import contextlib
import logging
import re
import socket
from dataclasses import replace
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import urlsplit

from todoimpl.sessions.phonestore import VIA

from . import device_push, pack, peer, upload
from .auth import DEFAULT_ORIGINS, kept_token, new_token
from .device_gate import Admission, Gate
from .reply import Reply, unchanged
from .routes import Router, SseReply
from .sse import stream
from .static import FileReply, StaticSite

if TYPE_CHECKING:
    from .backend import Backend
    from .late import Late

log = logging.getLogger("todoimpl.http")
DEFAULT_DIST = Path(__file__).resolve().parents[3] / "app" / "build" / "web"
LOOPBACK = ("127.0.0.1", "localhost")
DRAIN_LIMIT = 2 * 1024 * 1024
IDLE_TIMEOUT = 30
HOLD_MOST = 25.0  # under IDLE_TIMEOUT, and under what any proxy waits


def _wait(prefer: str) -> float:
    """Return how long the client lets a read wait for news (`Prefer: wait=25`, RFC 7240), 25 s at most."""
    found = re.search(r"\bwait=(\d{1,4})", prefer)
    return min(float(found.group(1)), HOLD_MOST) if found else 0.0


class AppServer(ThreadingHTTPServer):
    """ThreadingHTTPServer that carries its Router and the SSE keepalive interval."""

    daemon_threads = True
    router: Router
    gate: Gate
    heartbeat: float = 15.0  # seconds between SSE keepalives; tests shorten it


class Handler(BaseHTTPRequestHandler):
    """Reads one request, asks the Router, writes the Reply or the event stream."""

    server: AppServer
    protocol_version = "HTTP/1.1"
    timeout = IDLE_TIMEOUT

    def do_GET(self) -> None:
        """GET: API, SSE or static."""
        self._guarded(self._get)

    def do_POST(self) -> None:
        """POST: an action."""
        self._guarded(self._post)

    def _guarded(self, step: Any) -> None:  # noqa: ANN401 - a bound method
        try:
            step()
        except BrokenPipeError, ConnectionResetError:
            log.debug("client went away during %s %s", self.command, self.path)
            self.close_connection = True

    def _admit(self) -> Admission | None:
        """Gate the request; a refused one is answered here and gives None."""
        hosts = self.headers.get_all("Host", [])
        verdict = self.server.gate.admit(self.command, self.path, hosts, self.headers.get_all("Cookie", []))
        if isinstance(verdict, Admission):
            return verdict
        self._send(verdict)
        return None

    def _get(self) -> None:
        if (access := self._admit()) is None:
            return
        gate = self.server.gate
        if gate.serves("GET", self.path):
            self._send(gate.redeem(self.path, (self.headers.get("User-Agent") or "")))
            return
        router, asked = self.server.router, self.headers.get("If-None-Match")
        prefer = self.headers.get("Prefer") or ""
        if "built" in prefer and self.path in router.kept:  # the relay compares two boards of this server
            reply: Reply | SseReply = router.kept[self.path].built()
        else:
            reply = router.held(self.path, asked, _wait(prefer)) or router.get(
                self.path, self.headers.get("Last-Event-ID"), local=access.local
            )
        if isinstance(reply, SseReply):
            self._sse(reply)
            return
        fresh, accept = unchanged(reply, asked), self.headers.get("Accept-Encoding")
        if isinstance(fresh, FileReply):
            fresh = fresh.load(accept, self.headers.get("Available-Dictionary"))
        if self.path not in router.kept:
            self._send(gate.renew(pack.packed(fresh, accept), access))
            return
        # The page reads which build answers here, so it need not ask `/version` as well.
        fresh = replace(fresh, headers=(*fresh.headers, ("X-Todoimpl-Build", router.build)))
        if asked and "delta" in prefer:  # not `asked` alone: a browser's own cache asks that way too
            small = pack.differed(fresh, self.path, accept, self.headers.get("Available-Dictionary"))
        else:
            small = pack.packed(fresh, accept)
        self._send(gate.renew(small, access))

    def _post(self) -> None:
        if (access := self._admit()) is None:
            return
        router = self.server.router
        if urlsplit(self.path).path == device_push.PATH:  # a hook on another device, with its own key
            self._send(device_push.handle(self.headers, self.rfile.read))
            return
        if self.server.gate.serves("POST", self.path):
            reply = self.server.gate.mint(
                access,
                self.headers.get("Origin"),
                self.headers.get("X-Todoimpl-Token"),
                expected=router.token,
                origins=router.origins,
            )
            self._send(reply)
            return
        if peer.owns(path := urlsplit(self.path).path):  # sessions on this PC, with their own token
            hub = getattr(router.backend, "peer_hub", None)
            self._send(peer.handle(hub, path, local=access.local, headers=self.headers, read=self.rfile.read))
            return
        if path == upload.PATH:  # streamed to disk, never read into memory
            self._send(upload.handle(router.token, router.origins, self.headers, self.rfile.read))
            return
        by_phone = access.local and self.headers.get("X-Todoimpl-Via") == "phone"  # the relay, for the phone
        via = VIA.set("phone" if by_phone else "web")
        try:
            reply = router.post(
                self.path,
                self.headers.get("Origin"),
                self.headers.get("X-Todoimpl-Token"),
                self.headers.get("Content-Length"),
                self.rfile.read,
            )
        finally:
            VIA.reset(via)
        self._send(reply)

    def _send(self, reply: Reply) -> None:
        self.send_response(reply.status)
        self.send_header("Content-Type", reply.ctype)
        if reply.status != HTTPStatus.NOT_MODIFIED:  # a 304 has no body, so a 0 here would lie about the file
            self.send_header("Content-Length", str(len(reply.body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in reply.headers:
            self.send_header(name, value)
        if reply.close:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(reply.body)
        if reply.close:
            self.close_connection = True
            self._drain()

    def _drain(self) -> None:
        """Swallow what the client is still sending so closing does not RST away our answer."""
        with contextlib.suppress(OSError):
            self.wfile.flush()
            self.connection.shutdown(socket.SHUT_WR)
            left = DRAIN_LIMIT
            while left > 0 and (chunk := self.connection.recv(65536)):
                left -= len(chunk)

    def _sse(self, reply: SseReply) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        def write(chunk: bytes) -> None:
            self.wfile.write(chunk)
            self.wfile.flush()

        stream(write, reply.snapshot, reply.events, reply.last_seq, self.server.heartbeat)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002, ANN401 - stdlib signature
        """Access log through logging, not stderr."""
        log.info("%s %s", self.address_string(), format % args)


def make_server(  # noqa: PLR0913 - bind address, site and build, all keyword seams
    backend: Backend | Late,
    host: str = "127.0.0.1",
    port: int = 8786,
    *,
    dist: Path = DEFAULT_DIST,
    build: str = "unknown",
    build_name: str | None = None,
    store: Path | None = None,
    share: float = 0.0,
) -> AppServer:
    """Bind a server on a loopback address; the bound loopback origin is always an allowed Origin."""
    if host not in LOOPBACK:
        msg = f"refusing to bind {host!r}: the server is loopback only"
        raise ValueError(msg)
    server = AppServer((host, port), Handler)
    token = kept_token(store / "csrf-token") if store else new_token()
    origins = (*DEFAULT_ORIGINS, f"http://127.0.0.1:{server.server_address[1]}")
    server.gate = Gate.create(server.server_address[1])
    server.router = Router(
        cast("Backend", backend),
        StaticSite(dist, token, build, build_name),
        token=token,
        origins=origins,
        build=build,
        store=store,
        share=share,
    )
    return server
