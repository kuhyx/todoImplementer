#!/usr/bin/env python3
"""Print kuhy's open manual work on the board, for the lock on his PC.

universal-todo-lock runs this (``~/.config/universal-todo-lock/sources/todoimpl.json``)
and reads a JSON list of ``{"id", "title", "notes", "url"}``. The rule is the one of
``app/lib/sync/given_tasks.dart``, which gives the phone's Tasks app the same list.
A board that does not answer is an error, never an empty list.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from typing import Any

BASE = f"http://localhost:{os.environ.get('TODOIMPL_APP_PORT', '8786')}"
MANUAL = "MANUAL WORK REQUIRED:"
TIMEOUT_SECONDS = 30


def manual_work(board: dict[str, Any], base: str = BASE) -> list[dict[str, str]]:
    """The open manual parts and cards of ``board``, each by its own id."""
    rows = []
    for card in board["tasks"]:
        if card["column"] == "done":
            continue
        parts = card.get("parts") or []
        found = [p for p in parts if p["state"] == "human"]
        if not parts and card["title"].startswith(MANUAL):
            found = [card]
        rows += [
            {
                "id": item["id"],
                "title": item["title"].removeprefix(MANUAL).strip(),
                "notes": "\n".join(filter(None, (card.get("repo"), item.get("your_steps")))),
                "url": f"{base}/#task={card['id']}",
            }
            for item in found
        ]
    return rows


def main(base: str = BASE) -> int:
    """Print the list; 1 with the reason when the board does not answer."""
    try:
        with urllib.request.urlopen(f"{base}/api/board", timeout=TIMEOUT_SECONDS) as reply:
            rows = manual_work(json.load(reply), base)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"the board at {base} gave no list: {exc!r}", file=sys.stderr)
        return 1
    print(json.dumps(rows, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
