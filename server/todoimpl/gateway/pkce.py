"""OpenRouter's browser sign-in (PKCE), run by the board (T2640, DOCS-tracking.md, "Getting a key").

kuhy (2026-11-29) asked for OpenRouter's login as well as Kilo's. OpenRouter has no device code. Instead it
sends the browser back to a callback URL with a one-time `code`, and that code buys an API key only together
with the `code_verifier` whose SHA-256 went out in the sign-in link (PKCE). So:

1. `signin.start` makes a fresh verifier and a `state` nonce, then hands the page `link(...)`. The callback is
   the board's own address (`callback`). On the PC that is `http://localhost:<port>`, which OpenRouter accepts
   on any port. On the phone it is the public https origin.
2. kuhy approves on openrouter.ai. The browser lands on `CALLBACK_PATH` with `code` and `state`, and the board
   swaps the code for a key (`exchange`), saves it and tests it like a pasted key. The board tab's next check
   then answers done.

The verifier and the key never leave the server. The nonce ties a callback to the sign-in the board started.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from urllib.parse import urlencode, urlsplit

from todoimpl.http.auth import PUBLIC_ORIGIN

from . import connect

AUTH = "https://openrouter.ai/auth"
EXCHANGE = "https://openrouter.ai/api/v1/auth/keys"
CALLBACK_PATH = "/api/gateway/signin/back"
LIFE = 600.0  # OpenRouter's code lives 10 minutes
LOOPBACK = ("127.0.0.1", "localhost")


def challenge(verifier: str) -> str:
    """Return the S256 code challenge for `verifier`: base64url of its SHA-256, no padding."""
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def callback(back: str) -> str:
    """Return where OpenRouter sends the browser back to, on this board's origin `back` (the page's own)."""
    if back == PUBLIC_ORIGIN:
        return PUBLIC_ORIGIN + CALLBACK_PATH
    parts = urlsplit(back)
    try:
        port = parts.port
    except ValueError:
        port = None
    if (
        parts.scheme == "http"
        and parts.hostname in LOOPBACK
        and port
        and back == f"http://{parts.hostname}:{port}"
    ):
        return f"http://localhost:{port}{CALLBACK_PATH}"  # OpenRouter's localhost rule names localhost
    msg = "OpenRouter can only come back to this board: open /gateway on the PC or at the public address"
    raise connect.ConnectError(msg)


def begin(back: str) -> tuple[str, str, str]:
    """Return (sign-in link, verifier, nonce) for one new sign-in that comes back to `back`."""
    verifier, nonce = secrets.token_urlsafe(48), secrets.token_urlsafe(24)
    query = {
        "callback_url": callback(back),
        "code_challenge": challenge(verifier),
        "code_challenge_method": "S256",
        "key_label": "todoImplementer",
        "state": nonce,
    }
    return f"{AUTH}?{urlencode(query)}", verifier, nonce


def body(code: str, verifier: str) -> dict[str, str]:
    """Return the POST body that swaps `code` for a key at `EXCHANGE`."""
    return {"code": code, "code_verifier": verifier, "code_challenge_method": "S256"}
