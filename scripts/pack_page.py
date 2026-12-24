#!/usr/bin/env python3
"""Writes a zstd copy (level 19) and a brotli copy beside each big file of the built page; `http/static.py` serves those.

Usage: python scripts/pack_page.py [<app/build/web>]. Copies that still hold their file's bytes are only touched, so
a new page build packs its script again and not the engine. Needs Python 3.14 or newer (`compression.zstd`); brotli
is 6 % smaller and takes the `brotli` program: without it there are only the zstd copies.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SMALL = 1024
TYPES = {".js", ".mjs", ".wasm", ".json", ".otf", ".ttf", ".bin", ".frag"}
UNUSED = ("skwasm", "wimp", "experimental")  # engines this page never loads


def brotli(file: Path) -> int | None:
    """Write `<file>.br` whole or not at all; return its size, None without the program."""
    program = shutil.which("brotli")
    if program is None:
        return None
    copy, new = file.with_name(file.name + ".br"), file.with_name(f"{file.name}.br.{os.getpid()}")
    done = subprocess.run([program, "-q", "11", "--lgwin=24", "-f", "-o", new, file], check=False)
    if done.returncode:
        new.unlink(missing_ok=True)
        return None
    new.touch()  # brotli gives its copy the file's own time; newer says "made from this file"
    new.replace(copy)
    return copy.stat().st_size


def pack(file: Path) -> tuple[int, int]:
    """Write `<file>.zst` and `<file>.br` unless they are right already; return the sizes before and after."""
    from compression import zstd  # noqa: PLC0415 - an older Python skips the packing (main)

    body, copy, small_copy = (
        file.read_bytes(),
        file.with_name(file.name + ".zst"),
        file.with_name(file.name + ".br"),
    )
    if copy.is_file() and zstd.decompress(copy.read_bytes()) == body:
        copy.touch()
        if small_copy.is_file():  # written after its zstd copy and removed before it: of the same bytes
            small_copy.touch()
            return len(body), small_copy.stat().st_size
        return len(body), brotli(file) or copy.stat().st_size
    small_copy.unlink(missing_ok=True)
    level, window = zstd.CompressionParameter.compression_level, zstd.CompressionParameter.window_log
    small = zstd.compress(body, options={level: 19, window: 23})  # a browser takes no window over 8 MB
    if len(small) > len(body) * 0.95:
        copy.unlink(missing_ok=True)
        return len(body), len(body)
    copy.write_bytes(small)
    return len(body), brotli(file) or len(small)


def main() -> int:
    """Pack the page's files side by side."""
    if sys.version_info < (3, 14):
        print("pack_page.py: this Python has no zstd: the server packs while it answers")
        return 0
    root = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "app/build/web")
    files = [
        file
        for file in sorted(root.rglob("*"))
        if file.suffix in TYPES and file.stat().st_size > SMALL and not file.name.startswith(UNUSED)
    ]
    with ThreadPoolExecutor(4) as pool:
        sizes = list(pool.map(pack, files))
    print(
        f"pack_page.py: {len(files)} files, {sum(s for s, _ in sizes):,} -> {sum(s for _, s in sizes):,} bytes"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
