"""Writes what the Python version answers for real panels: the twin of test/panels_test.dart.

Run: TODOIMPL_ROOT=FOLDER PYTHONPATH=../../server ../../.venv/bin/python tool/write_panel_answers.py OUT NAME...
FOLDER/HOME/data/token-dashboard/tokens.sqlite is a copy of the store.
"""

import json
import sys
from contextlib import closing
from pathlib import Path

from todoimpl.tokens_api import context, db, items, router, sessions

QUERIES = (
    "",
    "over=1.5",
    "scope=sub",
    "model=Opus&scope=main",
    "cwd=%2Fhome%2Fkuhy%2Fsrc%2Futils",
    "from=2026-12-01&to=2026-12-20",
)

out, *names = sys.argv[1:]
with closing(db.connect()) as conn:
    now = conn.execute("SELECT MAX(ts) FROM turns").fetchone()[0]
    found = [
        {"panel": name, "query": q, "out": router.PANELS[name].build(conn, db.parse_filters(conn, q, now))}
        for name in names
        if name not in {"session", "context_file", "items"}
        for q in QUERIES
    ]
    if "items" in names:
        windows = [(q, db.parse_filters(conn, q, now)) for q in QUERIES]
        found += [
            {"panel": "items", "query": q, "out": items.payload(conn, f, items.lookup)} for q, f in windows
        ]
    if "session" in names:
        keys = [r[0] for r in conn.execute("SELECT key FROM session_summary ORDER BY usd DESC LIMIT 40")]
        found += [{"panel": "session", "query": key, "out": sessions.detail(conn, key)} for key in keys]
    if "context_file" in names:
        listed = [r[0] for r in conn.execute("SELECT path FROM context_files LIMIT 12")]
        found += [{"panel": "context_file", "query": p, "out": context.file_detail(conn, p)} for p in listed]
Path(out).write_text(json.dumps({"now": now, "store": db.store_path(), "found": found}), encoding="utf-8")
