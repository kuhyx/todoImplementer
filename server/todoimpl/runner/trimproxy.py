"""Trim each board turn's API request before it leaves the machine (kuhy, 2026-11-28; DOCS-turns-lean.md).

Claude Code sends parts that no switch removes: the email notice, the environment block (working dir,
platform, shell, OS, model, date, two security lines) and a long Bash tool text. The identity line stays: a
plan login answers a request without it with a 429 (probed 2026-11-28). The turn host starts this proxy on
127.0.0.1 (a free port, one per turn, it dies with the host) and points claude's `ANTHROPIC_BASE_URL` at it.
Each `/v1/messages` body is trimmed and sent on to api.anthropic.com; the answer streams back byte for byte.
Screenshots are scaled down to a 1,280-pixel long side (`imgshrink.py`). A cache marker on a dropped block
moves to the block before it, so the prompt cache keeps its breakpoints. The proxy holds no credential:
claude's own headers go through as sent. A turn that already has a base URL (the free gateway) is left
alone; `TODOIMPL_TRIM=0` turns the proxy off. A body the trim does not understand goes through unchanged.
"""

from __future__ import annotations

import copy
import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from todoimpl.runner import imgshrink

BASE_VAR = "ANTHROPIC_BASE_URL"
OFF_VAR = "TODOIMPL_TRIM"
UPSTREAM = "api.anthropic.com"
UPSTREAM_TIMEOUT = 900.0  # seconds one read of the upstream answer may stall (a long thinking stream)
CHUNK = 65536
ENV_HEAD = "# Environment\n"
CONTEXT_HEAD = "<system-reminder>\nAs you answer the user's questions, you can use the following context:\n"
EMAIL_SECTION = "# userEmail"
BASH_TEXT = (
    "Run a bash command and return its output. `timeout` is in ms. A command over 40 s goes "
    "through `run_job`. Shell state does not persist between calls."
)
BASH_PARAMS = {"command": "The command", "description": "What it does, in 5-10 words"}
HOP = frozenset(
    {"connection", "keep-alive", "transfer-encoding", "content-length", "host", "proxy-connection"}
)

type Block = dict[str, Any]


class _Cache:
    """Carry a dropped block's cache marker to the last block kept before it (prompt order)."""

    def __init__(self) -> None:
        self.last: Block | None = None

    def keep(self, block: Block) -> Block:
        self.last = block
        return block

    def drop(self, block: Block) -> None:
        mark = block.get("cache_control")
        if mark is not None and self.last is not None and "cache_control" not in self.last:
            self.last["cache_control"] = mark


def _bash(tool: Block) -> None:
    """Shorten the Bash tool's text: one line, and the two parameters a call fills."""
    tool["description"] = BASH_TEXT
    for name, prop in tool.get("input_schema", {}).get("properties", {}).items():
        if name in BASH_PARAMS:
            prop["description"] = BASH_PARAMS[name]
        else:
            prop.pop("description", None)


def _no_email(text: str) -> str | None:
    """Return the context reminder without its userEmail section; None when no section is left."""
    lines, out, skip = text.split("\n"), [], False
    for line in lines:
        if line.startswith("# "):
            skip = line.strip() == EMAIL_SECTION
        elif skip and not line.strip():
            skip = False
        if not skip:
            out.append(line)
    if not any(line.startswith("# ") for line in out):
        return None
    return "\n".join(out)


def _blocks(content: str | list[Block]) -> list[Block]:
    return [{"type": "text", "text": content}] if isinstance(content, str) else content


def _message(msg: Block, cache: _Cache) -> Block | None:
    """Return the message with its trimmed blocks, None when none is left."""
    kept = []
    for block in _blocks(msg.get("content", [])):
        text = block.get("text", "") if block.get("type") == "text" else ""
        if msg.get("role") == "system" and text.startswith(ENV_HEAD):
            cache.drop(block)
            continue
        if text.startswith(CONTEXT_HEAD) and EMAIL_SECTION in text:
            rest = _no_email(text)
            if rest is None:
                cache.drop(block)
                continue
            block["text"] = rest
        imgshrink.shrink_block(block)
        kept.append(cache.keep(block))
    return {**msg, "content": kept} if kept else None


def trim(req: Block) -> Block:
    """Return a copy of a Messages API body without the parts a board turn does not use."""
    out = copy.deepcopy(req)
    cache = _Cache()
    for tool in out.get("tools", []):
        if tool.get("name") == "Bash":
            _bash(tool)
        cache.keep(tool)
    for block in out.get("system", []) if isinstance(out.get("system"), list) else []:
        cache.keep(
            block
        )  # the identity line stays: without it the plan login answers 429 (probed 2026-11-28)
    out["messages"] = [m for m in (_message(msg, cache) for msg in out.get("messages", [])) if m is not None]
    return out


def _body(path: str, raw: bytes, encoding: str | None) -> bytes:
    """Return the body to send on: trimmed for a messages call, as sent for anything else."""
    if encoding or not path.split("?", maxsplit=1)[0].startswith("/v1/messages"):
        return raw
    try:
        req = json.loads(raw)
        return json.dumps(trim(req), ensure_ascii=False).encode() if isinstance(req, dict) else raw
    except ValueError, TypeError, KeyError, AttributeError:
        return raw


def connect() -> http.client.HTTPConnection:
    """Open the upstream connection of one request (tests point it at a local fake)."""
    return http.client.HTTPSConnection(UPSTREAM, timeout=UPSTREAM_TIMEOUT)


class _Handler(BaseHTTPRequestHandler):
    def _forward(self) -> None:
        size = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(size) if size else b""
        body = _body(self.path, raw, self.headers.get("content-encoding"))
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        headers["Host"] = UPSTREAM
        if body or size:
            headers["Content-Length"] = str(len(body))
        conn = connect()
        try:
            conn.request(self.command, self.path, body=body or None, headers=headers)
            resp = conn.getresponse()
        except OSError as exc:  # claude retries a 5xx
            conn.close()
            self._fail(exc)
            return
        try:
            self.send_response_only(resp.status, resp.reason)
            for key, value in resp.getheaders():
                if key.lower() not in HOP:
                    self.send_header(key, value)
            self.send_header("Connection", "close")
            self.end_headers()
            while chunk := resp.read1(CHUNK):
                self.wfile.write(chunk)
                self.wfile.flush()
        except OSError:
            pass  # claude hung up, or the upstream stream broke: claude sees a cut stream and retries
        finally:
            conn.close()

    def _fail(self, exc: OSError) -> None:
        msg = json.dumps({"type": "error", "error": {"type": "api_error", "message": f"trim proxy: {exc}"}})
        data = msg.encode()
        self.send_response_only(502)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    do_POST = do_GET = do_PUT = do_DELETE = do_PATCH = _forward  # noqa: N815 - http.server's method names

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - the base class's name
        """Log nothing: the host's stderr is the turn's log."""


def serve(env: dict[str, str]) -> dict[str, str]:
    """Start the proxy for one turn's claude when it talks to api.anthropic.com; return claude's env."""
    if env.get(BASE_VAR) or env.get(OFF_VAR) == "0":
        return env
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    except OSError:  # no port: the turn runs untrimmed
        return env
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, name="trimproxy", daemon=True).start()
    return {**env, BASE_VAR: f"http://127.0.0.1:{srv.server_address[1]}"}
