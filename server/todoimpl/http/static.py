"""Flutter web build (`app/build/web`) serving; every served .html gets the CSRF token and build id injected as meta tags."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import html
import json
import mimetypes
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final
from urllib.parse import unquote

from .pack import coding, takes_coding
from .reply import Reply

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

# The app's own pages: each path is index.html, and the app opens the page its URL names (app/lib/shell).
PAGES = frozenset({"sessions", "usage", "archive", "issues", "gateway"})

PACKED: Final = {
    "br": ".br",
    "zstd": ".zst",
}  # `scripts/pack_page.py` writes these beside each big file, best first
# A file whose folder names its content (`scripts/release_page.py`): a script, a font or icon, the drawing engine.
_RELEASED: Final = re.compile(r"(app|assets|engine)-([0-9a-f]{12})/(.+)")
_FOR_GOOD: Final = ("Cache-Control", "private, max-age=31536000, immutable")


@dataclass(frozen=True)
class FileReply(Reply):
    """A file still on disk: only a browser that lacks it makes the server read it."""

    path: Path = Path()

    def load(self, accept: str | None, available: str | None = None) -> Reply:
        """Return the reply with the file's bytes, packed ones when the client takes them and they are new.

        `available` names the older file the browser holds: then only the difference to that one goes out.
        `X-Size` is the size unpacked: the page's loader counts those bytes.
        """
        info = self.path.stat()
        headers = (*self.headers, ("X-Size", str(info.st_size)))
        takes = {name for name in ("br", "dcz") if takes_coding(accept, name)}
        if coding(accept) == "zstd":
            takes.add("zstd")
        if "dcz" in takes and (old := _digest(available)):
            with contextlib.suppress(OSError):
                body = self.path.with_name(f"{self.path.name}.{old}.dcz").read_bytes()
                extra = (("Vary", "Accept-Encoding, Available-Dictionary"), ("Content-Encoding", "dcz"))
                return Reply(200, body, self.ctype, (*headers, *extra))
        for name, suffix in PACKED.items():
            packed = self.path.with_name(self.path.name + suffix)
            if name in takes and packed.is_file() and packed.stat().st_mtime_ns >= info.st_mtime_ns:
                extra = (("Vary", "Accept-Encoding"), ("Content-Encoding", name))
                return Reply(200, packed.read_bytes(), self.ctype, (*headers, *extra))
        return Reply(200, self.path.read_bytes(), self.ctype, headers)


def _digest(available: str | None) -> str | None:
    """Return the SHA-256 (hex) in an `Available-Dictionary` header."""
    with contextlib.suppress(ValueError):
        raw = base64.b64decode((available or "").strip().strip(":"), validate=True)
        return raw.hex() if len(raw) == hashlib.sha256().digest_size else None
    return None


class StaticSite:
    """Serve files strictly inside root; unknown or escaping paths give None."""

    def __init__(self, root: Path, token: str, build: str, build_name: str | None = None) -> None:
        """Serve root; every .html page is stamped with token, build and its name (the build when none)."""
        self.root = root.resolve()
        self.token = token
        self.build = build
        self.build_name = build_name or build
        self.apps = self.root.parent / "apps"  # the last releases of the app
        self._tags: dict[Path, tuple[tuple[int, int], str]] = {}  # file -> (its mtime and size, its ETag)

    def _release(self) -> dict[str, Any] | None:
        """Return what `release_page.py` says of the built page, None for a page without a release."""
        with contextlib.suppress(OSError, ValueError):
            said: dict[str, Any] = json.loads((self.root / ".release").read_text(encoding="utf-8"))
            if (self.apps / said["app"] / "main.dart.js").is_file():
                return said
        return None

    def _releases(self) -> Iterator[dict[str, Any]]:
        """Yield the releases on disk."""
        for note in sorted(self.apps.glob("*/release.json")):
            with contextlib.suppress(OSError, ValueError):
                yield json.loads(note.read_text(encoding="utf-8"))

    def _named(self) -> str | None:
        """Return the `todoimpl-app` tag's content: the release to start, and older ones that may start first."""
        said = self._release()
        if said is None:
            return None
        same = (r for r in self._releases() if r["engine"] == said["engine"] and r["app"] != said["app"])
        return json.dumps({**said, "older": {r["app"]: r["assets"] for r in same}}, separators=(",", ":"))

    def _file(self, rel: str) -> tuple[Path, tuple[tuple[str, str], ...]] | None:
        """Return the file of a request path and the headers of one named after its content."""
        if (found := _RELEASED.fullmatch(rel)) is None:
            target = (self.root / rel).resolve()
            return (target, ()) if target.is_relative_to(self.root) else None
        kind, name, inner = found.groups()
        base = self.apps / name
        if kind == "engine":
            said = self._release()
            base = self.root / "canvaskit"
            if said is None or said["engine"] != name:
                return None  # another engine under this name would stay in the browser for good
        elif kind == "assets":
            held = next((r["app"] for r in self._releases() if r["assets"] == name), None)
            if held is None:
                return None
            base = self.apps / held
        target = (base / inner).resolve()
        if not target.is_relative_to(base):
            return None
        headers: tuple[tuple[str, str], ...] = (_FOR_GOOD,)
        if kind == "app" and target.suffix == ".js":
            headers = (_FOR_GOOD, ("Use-As-Dictionary", f'match="/app-*/{target.relative_to(base)}"'))
        return target, headers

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
        if named := self._named():
            stamps.append(("todoimpl-app", named))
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
        if (found := self._file(rel)) is None:
            return None
        target, named = found
        if rel.strip("/") in PAGES:
            target = self.root / "index.html"
        if not target.is_file():
            return None
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/"):
            ctype += "; charset=utf-8"
        if target.suffix == ".html":
            page = self._index(target.read_text(encoding="utf-8"), local=local)
            if still is not None:
                page = page.replace("<body>", "<body>" + still(), 1)
            return Reply(200, page.encode(), ctype, (("Cache-Control", "no-store"),))
        # No name in a Flutter build carries a hash, so a file asked for by that name may not be used across a
        # deploy unasked: the browser asks each time and gets a 304 for a file it already has.
        headers = (*(named or (("Cache-Control", "no-cache"),)), ("ETag", self._tag(target)))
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
