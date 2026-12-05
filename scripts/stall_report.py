#!/usr/bin/env python3
"""Print the stall log as a table: episodes per signature before/after each shipped guard, and every
`stall-model` episode with the stream gap behind it. Read-only. `--longest CARD` prints a card's longest stream
gap in seconds (the live criterion for a model wait). Usage: stall_report.py [--root DIR] [--longest CARD [--since EPOCH]]."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from todoimpl.stall import tally  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.home() / ".cache" / "todoImplementer")
    parser.add_argument("--longest", metavar="CARD")
    parser.add_argument("--since", type=float, default=0.0)
    args = parser.parse_args(argv)
    if args.longest:
        print(f"{tally.longest(args.root / args.longest, args.since):.1f}")
        return 0
    sys.stdout.write(tally.render(tally.episodes(args.root / "stalls.jsonl"), args.root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
