"""GET routes that live in their own modules: the umbrella track, note images (T2535), the OmniRoute panel, a session's
transcript, the archive of every note."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from todoimpl.newtask import imagelinks, images

from . import archive, gateway, umbrella
from . import sessions as sessions_http
from .reply import Reply, error_reply

if TYPE_CHECKING:
    from collections.abc import Callable

    from .backend import Backend

IMAGE_PATH = re.compile(r"/api/image/(.*)")
MAX_AGE = (("Cache-Control", "private, max-age=86400"),)  # a dufs image never changes under its name


def route(path: str, backend: Backend, query: str = "") -> Callable[[], Reply] | None:
    """Return the handler for an umbrella, image or OmniRoute panel path, None for any other path."""
    if path == gateway.GET_PATH:  # T2636
        return gateway.listing
    if path == gateway.CALLBACK_PATH:  # T2640: OpenRouter's sign-in comes back here
        return lambda: gateway.landing(query)
    if path == archive.GET_PATH:  # the app's Notes page (82fa6b6d-0)
        return lambda: archive.listing(backend, query)
    if match := IMAGE_PATH.fullmatch(path):
        return lambda: image(match.group(1))
    if found := sessions_http.TRANSCRIPT_PATH.fullmatch(path):
        return lambda: sessions_http.transcript_page(found.group(1), query)
    return umbrella.route(path, backend)


def image(rest: str) -> Reply:
    """Answer one note image's bytes: 400 for a bad name or path, 404 when it is no image here."""
    folder, _, file = rest.partition("/")  # a third segment stays in `file` and fails its name check
    try:
        data, ctype = imagelinks.read(images.root(), folder, file)
    except imagelinks.ImageLinkError as exc:
        code = "bad_request" if "name" in str(exc) or "outside" in str(exc) else "not_found"
        return error_reply(code, str(exc))
    return Reply(200, data, ctype, MAX_AGE)
