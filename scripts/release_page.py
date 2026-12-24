#!/usr/bin/env python3
"""Keeps each built page as a release a browser may hold for good (DOCS-page-load.md, "The page loads each file once").

Usage: python scripts/release_page.py [<app/build/web>], after `pack_page.py`.

No file of a Flutter build carries a hash in its name, so a browser had to ask for each one on each load, and a
deploy sent 0.9 MB of script again. A release is the app's own files in `app/build/apps/<hash>/`, served as
`/app-<hash>/`, its fonts and icons as `/assets-<hash>/` (`http/static.py`): the name says the content. The last
releases stay, for a page that opens with the app it already holds and gets the new one behind it, and as what
the new script is sent as a difference to (RFC 9842, `.dcz` files). `build/web/.release` names the release the
page starts.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

KEEP = 8  # releases on disk; a browser that holds an older app downloads the new one before it starts
OLDER = 4  # the last releases a script is packed as a difference to: 2 s of one core for each
MAIN = "main.dart.js"
FIRST = (  # what the app reads before its first picture, next to its scripts and the engine
    "assets/AssetManifest.bin.json",
    "assets/FontManifest.json",
    "assets/fonts/MaterialIcons-Regular.otf",
    "assets/fonts/fallback/Roboto-Regular.ttf",
)
PACKED = (".zst", ".br", ".dcz")
DCZ_MAGIC = b"\x5e\x2a\x4d\x18\x20\x00\x00\x00"  # before the zstd frame, with the dictionary's SHA-256


def own(web: Path) -> list[Path]:
    """Return the app's own files: its script, the starter and the assets."""
    files = [web / MAIN, web / "flutter_bootstrap.js", *(web / "assets").rglob("*")]
    return sorted(f for f in files if f.is_file() and f.suffix not in PACKED)


def digest(files: list[Path], root: Path) -> str:
    """Return a short hash of the files' names and bytes."""
    total = hashlib.blake2b(digest_size=6)
    for file in files:
        total.update(f"{file.relative_to(root)}\0".encode() + hashlib.sha256(file.read_bytes()).digest())
    return total.hexdigest()


def differ(new: Path, old: Path) -> int:
    """Write `new` as its difference to `old`, named after the old file's SHA-256; return its size."""
    from compression import zstd  # noqa: PLC0415 - as in pack_page.py

    known = old.read_bytes()
    sha, level = hashlib.sha256(known), zstd.CompressionParameter
    options = {level.compression_level: 19, level.window_log: 23, level.enable_long_distance_matching: 1}
    book = zstd.ZstdDict(known, is_raw=True).as_prefix
    body = DCZ_MAGIC + sha.digest() + zstd.compress(new.read_bytes(), options=options, zstd_dict=book)
    new.with_name(f"{new.name}.{sha.hexdigest()}.dcz").write_bytes(body)
    return len(body)


def releases(apps: Path) -> list[Path]:
    """Return the kept releases, newest first."""
    kept = [d for d in apps.iterdir() if d.is_dir() and re.fullmatch(r"[0-9a-f]{12}", d.name)]
    return sorted(kept, key=lambda d: d.stat().st_mtime_ns, reverse=True)


def slim(page: str) -> str:
    """Return index.html without its scripts' comments and its indents: it goes out whole on each load."""
    return "\n".join(line.strip() for line in page.splitlines() if not re.match(r"\s*(//|$)", line))


def release(web: Path) -> dict[str, object]:
    """Keep the page's app as a release, whole or not at all, and return what `.release` says."""
    apps = web.parent / "apps"
    apps.mkdir(exist_ok=True)
    files = own(web)
    name = digest(files, web)
    engine = digest(sorted((web / "canvaskit").rglob("canvaskit.*[ms]")), web)  # .js and .wasm
    assets = digest([f for f in files if f.is_relative_to(web / "assets")], web)
    said: dict[str, object] = {
        "app": name,
        "engine": engine,
        "assets": assets,
        "first": [f for f in FIRST if (web / f).is_file()],
    }
    target = apps / name
    if not target.is_dir():
        new = apps / f".new.{os.getpid()}"
        shutil.rmtree(new, ignore_errors=True)
        for file in files:
            copy = new / file.relative_to(web)
            copy.parent.mkdir(parents=True, exist_ok=True)
            for one in (file, *(file.with_name(file.name + kind) for kind in (".zst", ".br"))):
                if one.is_file():
                    shutil.copy2(one, copy.with_name(one.name))
        (new / "release.json").write_text(json.dumps(said), encoding="utf-8")
        older = releases(apps)[:OLDER]
        pairs = [
            (new / f.name, d / f.name)
            for d in older
            for f in files
            if f.suffix == ".js" and (d / f.name).is_file()
        ]
        with ThreadPoolExecutor(4) as pool:
            sizes = list(pool.map(differ, *zip(*pairs, strict=True))) if pairs else []
        print(f"release_page.py: {name}: {len(files)} files, {len(sizes)} differences, {sum(sizes):,} bytes")
        new.rename(target)
    os.utime(target)
    for old in releases(apps)[KEEP:]:
        shutil.rmtree(old, ignore_errors=True)
    index = web / "index.html"
    if index.is_file():
        index.write_text(slim(index.read_text(encoding="utf-8")), encoding="utf-8")
    note = web / f".release.{os.getpid()}"
    note.write_text(json.dumps(said), encoding="utf-8")
    note.replace(web / ".release")
    return said


def main() -> int:
    """Release the built page."""
    if sys.version_info < (3, 14):
        print("release_page.py: this Python has no zstd: the page is served without releases")
        return 0
    web = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "app/build/web")
    print(f"release_page.py: the page starts {release(web)['app']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
