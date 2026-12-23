"""CSRF defence for every POST: same-origin Origin header plus a random token that outlives a restart."""

from __future__ import annotations

import contextlib
import hmac
import secrets
from typing import TYPE_CHECKING

from todoimpl import atomic

if TYPE_CHECKING:
    from pathlib import Path

LENGTH = 40  # characters a kept token has at least
PUBLIC_ORIGIN = "https://agents.kuhy.duckdns.org"
DEFAULT_ORIGINS = ("http://127.0.0.1:8786", PUBLIC_ORIGIN)


def new_token() -> str:
    """Return a fresh random CSRF token."""
    return secrets.token_urlsafe(32)


def kept_token(path: Path) -> str:
    """Return the token kept at `path` (owner-only), made on first use.

    A page open across a restart still holds it: a token per start refused kuhy's long prompt with
    "bad token" (2026-12-23).
    """
    with contextlib.suppress(OSError, UnicodeDecodeError):
        if len(found := path.read_text(encoding="ascii").strip()) >= LENGTH:
            return found
    token = new_token()
    with contextlib.suppress(OSError):  # not kept: this start's own token, as before
        atomic.write_text(path, token, mode=0o600)
    return token


def check_post(
    origin: str | None, token: str | None, *, expected: str, origins: tuple[str, ...]
) -> str | None:
    """Return why the POST must be refused, or None when Origin and token are both right."""
    if origin not in origins:
        return "bad origin"
    if token is None or not hmac.compare_digest(token.encode(), expected.encode()):
        return "bad token"
    return None
