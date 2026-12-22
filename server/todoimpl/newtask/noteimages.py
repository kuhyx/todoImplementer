"""Numbered images for Send to Claude and New task: `image_ref` items, read, checked, written, named.

An `image_ref` (contracts/requests.schema.json) is `{upload: <id>}` (staged by POST /api/upload, the page's
way, 10 MB) or `{data_b64}` (inline, the phone's way through the relay, 6 MB). Item N is `[Image #N]` in
kuhy's text. An image's type comes from its first bytes, never the name: png, jpeg, webp or gif. A staged
upload that is no image is a file (kuhy, 2026-12-22: "attach anything not only images ... files, pdfs,
documents, binaries whatever"): `[File #N]`, up to `uploads.MAX_FILE`, its extension from its name; so is
`{data_b64, name}` inline (the phone's session send). N counts images and files together.
"""

from __future__ import annotations

import base64
import binascii
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from . import images, uploads

if TYPE_CHECKING:
    from collections.abc import Sequence

MAX_IMAGE = 10 * uploads.MB
MAX_INLINE = 6 * uploads.MB  # 8 of them as base64 fit the 40 MB new-task body
MAX_IMAGES = 1000  # no real cap (kuhy, 2026-11-21): the bytes are capped, uploads.MAX_TASK (T2426)
KINDS = ((b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpg"), (b"GIF87a", "gif"), (b"GIF89a", "gif"))
NOT_IMAGE = "is not a PNG, JPEG, WebP or GIF"
LEGEND = "(runner) kuhy attached images:"
FILES_LEGEND = "(runner) kuhy attached files:"


@dataclass(frozen=True)
class Named:
    """Inline bytes of a file that is no image, with the name its extension comes from."""

    blob: bytes
    name: str


type Ref = bytes | str | Named  # inline image bytes, a staged upload id, or an inline named file


class ImageError(ValueError):
    """A list of image refs the server refuses; the message is what the page shows."""


@dataclass(frozen=True)
class Picture:
    """One checked image: its extension and its bytes (inline) or its staged file."""

    ext: str
    source: bytes | Path


def kind(head: bytes) -> str | None:
    """Return the extension the first bytes prove, or None when they are no png, jpeg, webp or gif."""
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return next((ext for magic, ext in KINDS if head.startswith(magic)), None)


def _ref(number: int, item: object) -> Ref:
    bad = ImageError(f"image {number} must be {{upload}} or {{data_b64, name?}}")
    if not isinstance(item, dict) or not item:
        raise bad
    if set(item) == {"upload"} and isinstance(value := item["upload"], str) and uploads.ID.fullmatch(value):
        return value
    value, name = item.get("data_b64"), item.get("name", "")
    if not set(item) <= {"data_b64", "name"} or not isinstance(value, str) or not isinstance(name, str):
        raise bad
    try:
        blob = base64.b64decode(value, validate=True)
    except binascii.Error:
        msg = f"image {number} is not base64"
        raise ImageError(msg) from None
    if len(blob) > MAX_INLINE:
        msg = f"image {number} is over {MAX_INLINE // uploads.MB} MB"
        raise ImageError(msg)
    if kind(blob[:12]) is not None:
        return blob
    if not name.strip():  # without a name only an image comes inline
        msg = f"image {number} {NOT_IMAGE}"
        raise ImageError(msg)
    return Named(blob, name)


def parse(raw: object) -> tuple[Ref, ...]:
    """Return the refs of a body's `images` list in order; raise ImageError on any bad one."""
    if not isinstance(raw, list) or len(raw) > MAX_IMAGES:
        msg = f"images must be a list of at most {MAX_IMAGES}"
        raise ImageError(msg)
    refs: list[Ref] = []
    for number, item in enumerate(raw, 1):
        ref = _ref(number, item)
        if isinstance(ref, str) and ref in refs:
            msg = f"image {number} repeats an upload"
            raise ImageError(msg)
        refs.append(ref)
    return tuple(refs)


def _source(ref: Ref, base: Path) -> tuple[bytes, int, bytes | Path, str]:
    """Return (first bytes, size, source, name) of one ref; a staged one must still be there."""
    if isinstance(ref, bytes):
        return ref[:12], len(ref), ref, ""
    if isinstance(ref, Named):
        return ref.blob[:12], len(ref.blob), ref.blob, ref.name
    staged = uploads.claim((ref,), base)
    if isinstance(staged, str):
        raise ImageError(staged)
    (found,) = staged
    with found.path.open("rb") as file:
        return file.read(12), found.size, found.path, found.name


def resolve(refs: Sequence[Ref], base: Path) -> tuple[Picture, ...]:
    """Check every ref by size and first bytes before anything moves; raise ImageError on a bad one."""
    out: list[Picture] = []
    for number, ref in enumerate(refs, 1):
        head, size, source, name = _source(ref, base)
        ext = kind(head)
        if ext is None and not name:  # nameless inline bytes are the phone's old image way: images only
            msg = f"image {number} {NOT_IMAGE}"
            raise ImageError(msg)
        cap = MAX_IMAGE if ext is not None else uploads.MAX_FILE
        if size > cap:
            msg = f"{'image' if ext is not None else 'file'} {number} is over {cap // uploads.MB} MB"
            raise ImageError(msg)
        out.append(Picture(ext or images.extension_of(name), source))
    return tuple(out)


def write(pictures: Sequence[Picture], folder: Path, stem: str) -> tuple[Path, ...]:
    """Copy each picture to `<folder>/<stem><N>.<ext>` (N from 1); answer the absolute paths."""
    paths = []
    for number, picture in enumerate(pictures, 1):
        target = (folder / f"{stem}{number}.{picture.ext}").absolute()
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(picture.source, bytes):
            target.write_bytes(picture.source)
        else:
            shutil.copyfile(picture.source, target)
        paths.append(target)
    return tuple(paths)


def release(pictures: Sequence[Picture]) -> None:
    """Drop the staging dirs of the uploads once their copies are in use."""
    for picture in pictures:
        if isinstance(picture.source, Path):
            shutil.rmtree(picture.source.parent, ignore_errors=True)


def is_image(path: Path) -> bool:
    """Return whether a written attachment is an image by its bytes (`[Image #N]`), else a file."""
    try:
        with path.open("rb") as file:
            return kind(file.read(12)) is not None
    except OSError:
        return False


def legend(paths: Sequence[Path]) -> str:
    """Return the lines that map `[Image #N]` / `[File #N]` to its file for the session, or "" without any."""
    lines = [
        f"[{'Image' if is_image(path) else 'File'} #{number}] = {path}"
        for number, path in enumerate(paths, 1)
    ]
    head = LEGEND if all(map(is_image, paths)) else FILES_LEGEND
    return "\n".join([head, *lines]) if lines else ""
