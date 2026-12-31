"""Print contracts/relay-calls.json: every routed relay kind with a sample body and the HTTP call it stands for.

The PC page's Dart table (`app/lib/sync/http_calls.dart`) and the server's (`relay/kinds.py`) are both tested
against that file, so a kind added on one side alone fails a test. Regenerate it with `make relay-calls`.
"""

from __future__ import annotations

import json
from typing import Any

from todoimpl.relay import kinds

READS: dict[str, list[dict[str, Any]]] = {
    "task_detail": [{"card": "T 1/a"}, {"card": "T 1/a", "diff": False}],
    "task_issues": [{"card": "T1"}],
    "task_shot": [{"card": "T1", "name": "r1/live-1.png"}],
    "umbrella": [{"card": "T1"}],
    "umbrella_log": [{"card": "T1", "log": "w1.log"}],
    "tokens": [{"path": "/overview", "query": "days=7&repo=a"}, {"path": "", "query": ""}],
    "session_transcript": [{"id": "s1"}, {"id": "s1", "before": 40}, {"id": "s1", "after": 90}],
    "image_get": [{"folder": "2026", "file": "a b.png"}],
    "notes": [{"since": ""}, {"since": "2026-12-31T13:20:00.123Z-0000-ab12-9f"}],
}


def sample(kind: str) -> list[dict[str, Any]]:
    """Return the bodies to pin `kind` with."""
    if kind in READS:
        return READS[kind]
    return [{"card": "T 1/a", "group": "g1", "args": {"x": "ż"}}]


def rows() -> list[dict[str, Any]]:
    """Return one row per kind and sample body, in the table's order."""
    out = []
    for name, kind in kinds.ROUTED.items():
        for body in sample(name):
            call = kind.call(body)
            sent = json.loads(call.raw) if call.method == "POST" else None
            out.append(
                {"kind": name, "body": body, "method": call.method, "target": call.target, "sent": sent}
            )
    return out


def text() -> str:
    """Return the file's content."""
    return json.dumps(rows(), ensure_ascii=False, indent=1) + "\n"


if __name__ == "__main__":
    print(text(), end="")
