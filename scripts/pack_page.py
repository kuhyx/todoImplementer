#!/usr/bin/env python3
"""Writes a zstd copy (level 19) beside each big file of the built page; `http/static.py` serves those.

Usage: python scripts/pack_page.py [<app/build/web>]. A copy that still holds its file's bytes is only touched, so
a new page build packs its script again and not the engine. Needs Python 3.14 or newer (`compression.zstd`).
"""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SMALL = 1024
TYPES = {".js", ".mjs", ".wasm", ".json", ".otf", ".ttf", ".bin", ".frag"}
UNUSED = ("skwasm", "wimp", "experimental")  # engines this page never loads


def pack(file: Path) -> tuple[int, int]:
    """Write `<file>.zst` unless it is right already; return the sizes before and after."""
    from compression import zstd  # noqa: PLC0415 - an older Python skips the packing (main)

    body, copy = file.read_bytes(), file.with_name(file.name + ".zst")
    if copy.is_file() and zstd.decompress(copy.read_bytes()) == body:
        copy.touch()
        return len(body), copy.stat().st_size
    level, window = zstd.CompressionParameter.compression_level, zstd.CompressionParameter.window_log
    small = zstd.compress(body, options={level: 19, window: 23})  # a browser takes no window over 8 MB
    if len(small) > len(body) * 0.95:
        copy.unlink(missing_ok=True)
        return len(body), len(body)
    copy.write_bytes(small)
    return len(body), len(small)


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
    print(f"pack_page.py: {len(files)} files, {sum(s for s, _ in sizes):,} -> {sum(s for _, s in sizes):,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
