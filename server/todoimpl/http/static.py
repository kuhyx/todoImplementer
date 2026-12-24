"""Flutter web build (`app/build/web`) serving; every served .html gets the CSRF token and build id injected as meta tags."""

from __future__ import annotations

import hashlib
import html
import mimetypes
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final
from urllib.parse import unquote

from .pack import coding
from .reply import Reply

if TYPE_CHECKING:
    from collections.abc import Callable

# The app's own pages: each path is index.html, and the app opens the page its URL names (app/lib/shell).
PAGES = frozenset({"sessions", "usage", "issues", "gateway"})

PACKED: Final = ".zst"  # `scripts/pack_page.py` writes this copy beside each big file


@dataclass(frozen=True)
class FileReply(Reply):
    """A file still on disk: only a browser that lacks it makes the server read it."""

    path: Path = Path()

    def load(self, accept: str | None) -> Reply:
        """Return the reply with the file's bytes, packed ones when the client takes them and they are new."""
        packed = self.path.with_name(self.path.name + PACKED)
        if coding(accept) == "zstd" and packed.is_file():
            if packed.stat().st_mtime_ns >= self.path.stat().st_mtime_ns:
                extra = (("Vary", "Accept-Encoding"), ("Content-Encoding", "zstd"))
                return Reply(200, packed.read_bytes(), self.ctype, (*self.headers, *extra))
        return Reply(200, self.path.read_bytes(), self.ctype, self.headers)


class StaticSite:
    """Serve files strictly inside root; unknown or escaping paths give None."""

    def __init__(self, root: Path, token: str, build: str, build_name: str | None = None) -> None:
        """Serve root; every .html page is stamped with token, build and its name (the build when none)."""
        self.root = root.resolve()
        self.token = token
        self.build = build
        self.build_name = build_name or build
        self._tags: dict[Path, tuple[tuple[int, int], str]] = {}  # file -> (its mtime and size, its ETag)

    def _index(self, page: str, *, local: bool) -> str:
        """Stamp the csrf token and build id: fill a shipped placeholder tag in place, else insert one.

        A local request also gets the `todoimpl-local` flag; a public one has any flag the page ships removed.
        """
        missing = ""
        stamps = [
            ("todoimpl-csrf", self.token),
            ("todoimpl-build", self.build),
            ("todoimpl-build-name", self.build_name),
        ]
        if local:
            stamps.append(("todoimpl-local", "1"))
        else:
            page = re.sub(r'<meta\s+name="todoimpl-local"[^>]*>', "", page)
        for name, value in stamps:
            tag = f'<meta name="{name}" content="{html.escape(value)}">'
            found = re.search(rf'<meta\s+name="{name}"[^>]*>', page)
            if found:
                page = page[: found.start()] + tag + page[found.end() :]
            else:
                missing += tag
        if not missing:
            return page
        if "</head>" in page:
            return page.replace("</head>", f"{missing}</head>", 1)
        return missing + page

    def serve(
        self, url_path: str, *, local: bool = False, still: Callable[[], str] | None = None
    ) -> Reply | None:
        """Return the file for url_path, or None when it is missing or outside the root.

        `local` says the request came from the PC (loopback Host); only then does a page carry the local flag.
        `still` draws what the page shows until the app runs (`still.py`).
        """
        rel = unquote(url_path).lstrip("/") or "index.html"
        if "\x00" in rel:
            return None
        target = (self.root / rel).resolve()
        if rel.strip("/") in PAGES:
            target = self.root / "index.html"
        if not target.is_relative_to(self.root) or not target.is_file():
            return None
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/"):
            ctype += "; charset=utf-8"
        if target.suffix == ".html":
            page = self._index(target.read_text(encoding="utf-8"), local=local)
            if still is not None:
                page = page.replace("<body>", "<body>" + still(), 1)
            return Reply(200, page.encode(), ctype, (("Cache-Control", "no-store"),))
        # No name in a Flutter build carries a hash, so nothing may be used across a deploy unasked: the
        # browser asks each time and gets a 304 for a file it already has (9 MB of script and wasm a load).
        headers = (("Cache-Control", "no-cache"), ("ETag", self._tag(target)))
        return FileReply(200, b"", ctype, headers, path=target)

    def _tag(self, file: Path) -> str:
        """Return the ETag of the file's content: a page build writes the engine's 5 MB anew, not differently."""
        info = file.stat()
        version = (info.st_mtime_ns, info.st_size)
        held = self._tags.get(file)
        if held is None or held[0] != version:
            with file.open("rb") as stream:
                digest = hashlib.file_digest(stream, lambda: hashlib.blake2b(digest_size=12)).hexdigest()
            held = self._tags[file] = (version, f'"{digest}"')
        return held[1]
