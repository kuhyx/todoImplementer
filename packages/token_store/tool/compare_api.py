"""Asks the Python router and the Dart program the same requests and prints where the answers differ.

Run: PYTHONPATH=../../server ../../.venv/bin/python tool/compare_api.py PROGRAM [PATH?QUERY...]
Without requests: what the app asks by default, every panel, one session and the errors.
"""

import json
import math
import subprocess
import sys
import time
from contextlib import closing

from todoimpl.http.tokens_kept import DEFAULTS
from todoimpl.tokens_api import db, router

DIGITS = 1e-13  # a sum over a set has another last digit each time Python starts


def differ(a: object, b: object, at: str = "") -> list[str]:
    """Return the places where two JSON values are not equal; the order of names counts."""
    if isinstance(a, dict) and isinstance(b, dict):
        if list(a) != list(b):
            return [f"{at}: names {list(a)} / {list(b)}"[:300]]
        return [line for name in a for line in differ(a[name], b[name], f"{at}.{name}")]
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{at}: {len(a)} / {len(b)} rows"]
        return [
            line for i, (x, y) in enumerate(zip(a, b, strict=True)) for line in differ(x, y, f"{at}[{i}]")
        ]
    if isinstance(a, float) and isinstance(b, int | float) and not isinstance(b, bool):
        return [] if math.isclose(a, b, rel_tol=DIGITS) else [f"{at}: {a!r} / {b!r}"]
    return [] if a == b and isinstance(a, bool) == isinstance(b, bool) else [f"{at}: {a!r} / {b!r}"[:300]]


def requests() -> list[tuple[str, str]]:
    """Return the default requests."""
    with closing(db.connect()) as conn:
        key = conn.execute("SELECT key FROM session_summary ORDER BY usd DESC").fetchone()[0]
        file = conn.execute("SELECT path FROM context_files").fetchone()[0]
    week = "from=2026-12-20&to=2026-12-27"
    panels = [(f"/api/tokens/panel/{name}", query) for name in router.PANELS for query in ("", week)]
    others = [
        ("/api/tokens/items", week + "&cwd=/home/kuhy/src/utils&t.items.sort=-calls&t.items.limit=3"),
        (f"/api/tokens/session/{key}", "t.stream.limit=5"),
        ("/api/tokens/context-file", f"path={file}"),
        ("/api/tokens/context-file", "path=/etc/passwd"),
        *((f"/api/tokens/{tail}", "") for tail in ("ab", "schema", "nothing", "session/none", "panel/none")),
        ("/api/other", ""),
    ]
    return [*DEFAULTS, *panels, *others]


program, *named = sys.argv[1:]
wanted = [(path, query) for path, _, query in (one.partition("?") for one in named)] or requests()
now = time.time()
router._now = lambda: now  # noqa: SLF001 - its seam for tests
wrong = 0
for path, query in wanted:
    status, body = router.handle(path, query)
    began = time.monotonic()
    command = [program, "--server", "../../server/todoimpl", "--now", repr(now), path, query]
    ran = subprocess.run(command, capture_output=True, text=True, check=False)
    took = time.monotonic() - began
    if ran.returncode:
        lines = [ran.stderr[:600]]
    else:
        lines = differ({"status": int(status), "body": json.loads(json.dumps(body))}, json.loads(ran.stdout))
    wrong += bool(lines)
    print(
        "DIFFERS" if lines else "same", f"{took:.2f}s", path, query, *lines[:4], sep="\n   " if lines else " "
    )
sys.exit(f"{wrong} of {len(wanted)} differ" if wrong else None)
